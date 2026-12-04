"""Second AiSensy account (4 Dec): split by number, resend from the other account, failover."""
import asyncio

from accounts.otp_providers import AiSensyPool, SendResult


class FakeAccount:
    channel, name = "whatsapp", "aisensy"

    def __init__(self, ok=True):
        self.ok, self.sent = ok, []

    async def send(self, phone, code, ttl):
        self.sent.append(phone)
        return SendResult(self.ok, "aisensy", "whatsapp", ref="r" if self.ok else None, error=None if self.ok else "HTTP 401")


def test_numbers_are_split_and_a_resend_uses_the_other_account():
    a, b = FakeAccount(), FakeAccount()
    pool = AiSensyPool([a, b])
    phones = [f"+9198200{n:05d}" for n in range(200)]
    for p in phones:
        asyncio.run(pool.send(p, "123456", 10))
    assert 70 <= len(a.sent) <= 130 and len(a.sent) + len(b.sent) == 200     # roughly half each
    p = phones[0]
    first = asyncio.run(pool.send(p, "1", 10, attempt=0)).provider
    again = asyncio.run(pool.send(p, "2", 10, attempt=1)).provider
    assert {first, again} == {"aisensy1", "aisensy2"}


def test_a_refused_send_tries_the_other_account():
    bad, good = FakeAccount(ok=False), FakeAccount()
    pool = AiSensyPool([bad, good])
    for n in range(20):
        res = asyncio.run(pool.send(f"+91900000{n:04d}", "1", 10))
        assert res.ok and res.provider == "aisensy2"
    all_bad = AiSensyPool([FakeAccount(ok=False), FakeAccount(ok=False)])
    res = asyncio.run(all_bad.send("+919000000001", "1", 10))
    assert not res.ok and "account" in res.error


def test_one_key_keeps_the_single_account(monkeypatch):
    from accounts import otp_providers
    monkeypatch.setenv("OTP_PROVIDER_MODE", "live")
    monkeypatch.setenv("AISENSY_API_KEY", "k1")
    monkeypatch.delenv("AISENSY_API_KEY_2", raising=False)
    monkeypatch.delenv("MSG91_AUTH_KEY", raising=False)
    s = otp_providers.build_senders()
    assert isinstance(s.whatsapp, otp_providers.AiSensyWhatsApp)
    monkeypatch.setenv("AISENSY_API_KEY_2", "k2")
    s = otp_providers.build_senders()
    assert isinstance(s.whatsapp, otp_providers.AiSensyPool) and len(s.whatsapp.accounts) == 2


def test_resend_moves_to_the_next_account_end_to_end(monkeypatch):
    from mongomock_motor import AsyncMongoMockClient

    from accounts import otp_service
    from accounts.otp_providers import Senders
    a, b = FakeAccount(), FakeAccount()
    senders = Senders(whatsapp=AiSensyPool([a, b]), sms=None)
    d = AsyncMongoMockClient()["t"]
    from datetime import timedelta

    from growth.clock import utcnow
    t = utcnow()
    asyncio.run(otp_service.request_otp(d, senders, "+919820011223", now=t))
    asyncio.run(otp_service.request_otp(d, senders, "+919820011223", now=t + timedelta(seconds=40)))
    assert len(a.sent) == 1 and len(b.sent) == 1                       # first code and the resend: different accounts
