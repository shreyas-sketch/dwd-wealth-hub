"""OTP delivery providers behind one interface.

    WhatsApp  — AiSensy API campaign on the approved Authentication template
                `AISENSY_OTP_CAMPAIGN` (Meta fixes the body: "<code> is your
                verification code", plus a Copy-code button).
    SMS       — MSG91 OTP API v5 on the DLT-registered template. We pass our
                own code (`otp=`), so verification stays in our database and
                behaves the same whichever channel delivered the code.
    Console   — development only: logs the code. Refused in production.

A new provider is one class with `channel`, `name` and `async send()`.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional, Protocol

import httpx

from core.http import shared_client

log = logging.getLogger("accounts.otp_providers")

AISENSY_URL = "https://backend.aisensy.com/campaign/t1/api/v2"
MSG91_OTP_URL = "https://control.msg91.com/api/v5/otp"


@dataclass
class SendResult:
    ok: bool
    provider: str
    channel: str
    ref: Optional[str] = None
    error: Optional[str] = None


class OtpSender(Protocol):
    channel: str
    name: str

    async def send(self, phone_e164: str, code: str, ttl_min: int) -> SendResult: ...


class AiSensyWhatsApp:
    channel, name = "whatsapp", "aisensy"

    def __init__(self, api_key: str, campaign: str, client: httpx.AsyncClient | None = None):
        self.api_key, self.campaign, self._client = api_key, campaign, client

    async def send(self, phone_e164: str, code: str, ttl_min: int) -> SendResult:
        payload = {
            "apiKey": self.api_key,
            "campaignName": self.campaign,
            "destination": phone_e164.lstrip("+"),
            "userName": os.environ.get("BRAND_NAME", "Coinzeye") + " user",
            "source": "otp",
            "templateParams": [code],
            # Authentication templates carry the code again on the Copy-code button.
            "buttons": [{"type": "button", "sub_type": "url", "index": 0,
                         "parameters": [{"type": "text", "text": code}]}],
        }
        try:
            r = await (self._client or shared_client()).post(AISENSY_URL, json=payload, timeout=10)
            body = r.json() if r.content else {}
            if r.status_code == 200 and (body.get("success") in (True, "true") or "submitted_message_id" in body):
                return SendResult(True, self.name, self.channel, ref=str(body.get("submitted_message_id") or ""))
            return SendResult(False, self.name, self.channel, error=f"HTTP {r.status_code}: {str(body)[:200]}")
        except Exception as e:  # noqa: BLE001
            return SendResult(False, self.name, self.channel, error=f"{type(e).__name__}: {e}")


class AiSensyPool:
    """Two or more AiSensy accounts (each its own WhatsApp number and approved OTP template).

    - Split: a phone number always starts on the same account, so the load is shared.
    - Resend: each new code for the same number within 15 minutes moves to the next account, so a code stuck on one
      WhatsApp number is sent again from a different one.
    - Failover: if an account refuses the send (bad key, out of balance, blocked), the next one is tried at once.
    The provider is recorded as aisensy1, aisensy2 … so Admin and the logs show which account sent each code."""
    channel, name = "whatsapp", "aisensy"
    rotates = True

    def __init__(self, accounts: list[AiSensyWhatsApp]):
        self.accounts = accounts

    def first_index(self, phone_e164: str, attempt: int = 0) -> int:
        import zlib
        return (zlib.crc32(phone_e164.encode()) + attempt) % len(self.accounts)

    async def send(self, phone_e164: str, code: str, ttl_min: int, attempt: int = 0) -> SendResult:
        start = self.first_index(phone_e164, attempt)
        first: Optional[SendResult] = None
        for k in range(len(self.accounts)):
            i = (start + k) % len(self.accounts)
            res = await self.accounts[i].send(phone_e164, code, ttl_min)
            res = SendResult(res.ok, f"aisensy{i + 1}", res.channel, res.ref,
                             None if res.ok else f"account {i + 1}: {res.error}")
            if res.ok:
                return res
            log.warning("AiSensy account %d failed, trying the next: %s", i + 1, (res.error or "")[:200])
            first = first or res
        return first


class Msg91Sms:
    channel, name = "sms", "msg91"

    def __init__(self, auth_key: str, template_id: str, client: httpx.AsyncClient | None = None):
        self.auth_key, self.template_id, self._client = auth_key, template_id, client

    async def send(self, phone_e164: str, code: str, ttl_min: int) -> SendResult:
        params = {"template_id": self.template_id, "mobile": phone_e164.lstrip("+"),
                  "otp": code, "otp_expiry": str(ttl_min)}
        try:
            r = await (self._client or shared_client()).post(MSG91_OTP_URL, params=params, timeout=10,
                                                            headers={"authkey": self.auth_key, "accept": "application/json"})
            body = r.json() if r.content else {}
            if r.status_code == 200 and body.get("type") == "success":
                return SendResult(True, self.name, self.channel, ref=body.get("request_id"))
            return SendResult(False, self.name, self.channel, error=f"HTTP {r.status_code}: {str(body)[:200]}")
        except Exception as e:  # noqa: BLE001
            return SendResult(False, self.name, self.channel, error=f"{type(e).__name__}: {e}")


class ConsoleSender:
    """Dev/test only — prints the code to the server log."""

    def __init__(self, channel: str = "sms"):
        self.channel, self.name = channel, "console"
        self.sent: list[tuple[str, str]] = []

    async def send(self, phone_e164: str, code: str, ttl_min: int) -> SendResult:
        self.sent.append((phone_e164, code))
        log.warning("DEV OTP for %s: %s", phone_e164, code)
        return SendResult(True, self.name, self.channel, ref="console")


@dataclass
class Senders:
    whatsapp: Optional[OtpSender]
    sms: Optional[OtpSender]


def clean_secret(name: str) -> str:
    """A key as pasted into a dashboard: drop surrounding whitespace, line breaks and quotes, which providers would
    otherwise reject as a wrong key (HTTP 401)."""
    return (os.environ.get(name) or "").strip().strip("\"'").strip()


def build_senders() -> Senders:
    """Reads env. WhatsApp is used only when the WHATSAPP_OTP flag is on (Admin › Features,
    or OTP_WHATSAPP_ENABLED=true) and AISENSY_API_KEY is set; otherwise SMS (MSG91).
    QA_MODE uses the console sender."""
    from core.settings import settings
    mode = os.environ.get("OTP_PROVIDER_MODE", "console" if settings.qa_mode else "live").lower()
    if mode == "console":
        if settings.is_production:
            raise RuntimeError("OTP_PROVIDER_MODE=console is not allowed in production")
        return Senders(whatsapp=ConsoleSender("whatsapp"), sms=ConsoleSender("sms"))
    from core.flags import is_on
    sms = None
    if os.environ.get("MSG91_AUTH_KEY") and os.environ.get("MSG91_OTP_TEMPLATE_ID"):
        sms = Msg91Sms(clean_secret("MSG91_AUTH_KEY"), clean_secret("MSG91_OTP_TEMPLATE_ID"))
    wa = None
    # The WhatsApp OTP switch chooses WhatsApp over SMS. When SMS isn't set up at all, WhatsApp is the only way in,
    # so it is used whatever the switch says (turning the switch off must never lock everyone out).
    if os.environ.get("AISENSY_API_KEY") and (is_on("WHATSAPP_OTP") or sms is None):
        main_campaign = clean_secret("AISENSY_OTP_CAMPAIGN") or "otp"
        accounts = [AiSensyWhatsApp(clean_secret("AISENSY_API_KEY"), main_campaign)]
        # More accounts: AISENSY_API_KEY_2 (+ AISENSY_OTP_CAMPAIGN_2 if its campaign has another name), _3 …
        for n in range(2, 6):
            if clean_secret(f"AISENSY_API_KEY_{n}"):
                accounts.append(AiSensyWhatsApp(clean_secret(f"AISENSY_API_KEY_{n}"),
                                                clean_secret(f"AISENSY_OTP_CAMPAIGN_{n}") or main_campaign))
        wa = accounts[0] if len(accounts) == 1 else AiSensyPool(accounts)
    if wa is None and sms is None:
        log.error("No OTP provider configured (MSG91_* / AISENSY_*). Logins will fail.")
    return Senders(whatsapp=wa, sms=sms)
