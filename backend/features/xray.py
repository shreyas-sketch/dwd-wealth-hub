"""Coin X-Ray (with Scam Check inside): one box takes a coin name, a contract address, a link
or a pasted message, and answers safe / risky / likely scam with the red flags.

POST /api/xray {query}        anonymous: settings.anon_xray_per_day a day; members: plan limit
GET  /api/xray/history

Rules decide the score and the flags (explainable, testable); the AI only writes the one-line
headline and "what the coin does" in plain English.
"""
from __future__ import annotations

import os

import ipaddress
import re
from datetime import date
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import appsettings
import llm
import market
import plans
from auth import optional_user
from core.deps import user_dep
from core.vendors import vendor_mode
from features import DISCLAIMER, token_checks
from features.token_checks import BURN_WALLETS
from growth import events
from growth.clock import utcnow
from state import db
from util import iso, smart_round

router = APIRouter(tags=["xray"])

LEGIT_DOMAINS = {"kucoin.com", "binance.com", "coindcx.com", "wazirx.com", "mudrex.com", "coinbase.com",
                 "phantom.app", "metamask.io", "coingecko.com", "coinmarketcap.com", "delta.exchange",
                 "etherscan.io", "solscan.io", "bscscan.com", "jup.ag", "raydium.io", "uniswap.org",
                 "zebpay.com", "giottus.com", "bitbns.com", "okx.com", "bybit.com", "tradingview.com",
                 "opensea.io", "pancakeswap.finance", "trustwallet.com", "magiceden.io", "tensor.trade"}
# Price and explorer sites that list every coin, scams included: a link to one isn't "a crypto site we don't know",
# but it doesn't vouch for the coin either, so it gets no green flag (Day 2 QA, 4 Dec: a dexscreener link in a tip
# was called "Not a crypto site we know").
DATA_SITES = {"dexscreener.com", "dextools.io", "birdeye.so", "geckoterminal.com", "defined.fi", "pump.fun",
              "basescan.org", "arbiscan.io", "polygonscan.com", "tronscan.org", "solana.fm", "explorer.solana.com",
              "coinglass.com", "debank.com"}
BRANDS = {"kucoin", "binance", "coindcx", "wazirx", "mudrex", "coinbase", "phantom", "metamask", "trustwallet",
          "zebpay", "okx", "bybit", "uniswap", "pancakeswap", "opensea", "jupiter", "magiceden"}
BRAND_NAMES = {"kucoin": "KuCoin", "binance": "Binance", "coindcx": "CoinDCX", "wazirx": "WazirX", "mudrex": "Mudrex",
               "coinbase": "Coinbase", "phantom": "Phantom", "metamask": "MetaMask", "trustwallet": "Trust Wallet",
               "zebpay": "ZebPay", "okx": "OKX", "bybit": "Bybit", "uniswap": "Uniswap", "pancakeswap": "PancakeSwap",
               "opensea": "OpenSea", "jupiter": "Jupiter (jup.ag)", "magiceden": "Magic Eden"}
# Short names a fake site uses as a whole part of its address ("jup-airdrop-claim.com"). Whole parts only: too short
# to search inside words. Day 2 (5 Dec) shows Deepak's own Jupiter airdrop, so fake Jupiter claim sites will follow.
BRAND_ALIASES = {"jup": "jupiter"}
_LOOK = str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s", "7": "t", "!": "i", "|": "l"})


def _edits(a: str, b: str) -> int:
    """Edit distance where swapping two neighbouring letters counts as one edit (short strings only)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def lookalike_brand(host: str) -> Optional[str]:
    """'blnance.com', 'kuc0in.io', 'metamsk.app' → the brand being copied (1–2 letters off, or digits for letters)."""
    # Each dot label whole ("bin-ance") and each hyphen part on its own ("blnance-bonus" → "blnance"). A hyphen part
    # must be within one letter of the brand, and real English words near a brand name are skipped, so
    # "finance-news.com" or "balance-check.com" aren't called fakes.
    parts = []
    for label in host.split("."):
        parts.append((label.replace("-", ""), None))
        parts.extend((p, 1) for p in label.split("-") if p and "-" in label)
    for label, max_edits in parts:
        if label in COMMON_WORDS:
            continue
        lab = label.translate(_LOOK).replace("rn", "m").replace("vv", "w")
        if len(lab) < 4:
            continue
        for b in BRANDS:
            allowed = max_edits if max_edits is not None else (1 if len(b) < 7 else 2)
            if lab == b or (len(b) >= 5 and abs(len(lab) - len(b)) <= 2 and _edits(lab, b) <= allowed):
                return b
    return None


COMMON_WORDS = {"finance", "balance", "advance", "romance", "nuance", "insurance", "binary", "kitchen", "okay",
                "metal", "meta", "trust", "coins", "phantom", "ledger", "bitcoin", "crypto", "exchange", "market",
                "jupyter"}
ODD_TLDS = {"xyz", "top", "click", "live", "site", "online", "shop", "icu", "buzz", "cc", "vip", "club", "work",
            "loan", "win", "bid", "rest", "gq", "tk", "ml", "cf"}
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "cutt.ly", "rb.gy", "is.gd", "t.me", "wa.me", "chat.whatsapp.com"}
LINK_WORDS = ("airdrop", "claim", "giveaway", "double", "bonus", "reward", "connect-wallet", "walletconnect",
              "verify", "validate", "support", "recover", "unlock", "kyc", "free-crypto", "doubler", "profit",
              "earn", "mining", "payout", "withdraw", "wallet-sync", "presale", "restore", "seed-phrase", "rectify")
# Bump when the X-Ray rules change, so saved results (the radar) are checked again under the new rules.
XRAY_RULES_VERSION = 10

URL_RE = re.compile(r"(https?://[^\s]+|(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s]*)?)", re.I)
EVM_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
SOL_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

MSG_RULES: list[tuple[str, str, str, str]] = [   # (regex, severity, title, detail)
    # Hinglish too (workshop 2 Dec): forwarded tips in India often read "10x pakka", "sirf aaj", "loss nahi hoga".
    (r"guarantee|assured|fixed (daily |monthly |weekly )?(return|profit|income)|risk[- ]?free|\bpakka\b|sure[- ]?shot|"
     r"\b100 ?% (sure|profit|return|safe)|\b(no|zero) loss\b|loss nahi|\bsurety\b",
     "high", "Promises guaranteed returns", "Nobody can guarantee crypto returns. This is the most common scam line."),
    (r"\b\d{1,3}\s?% (daily|per day|a day|weekly|per week|monthly|per month)",
     "high", "Promises a fixed % every day/week/month", "Fixed high returns are how Ponzi schemes pull people in."),
    (r"double (your|it|them|the|my)|2x your|triple your|10x (in|within)|multiply your|paisa double|paise double|"
     r"double (ho|kar|milega|hoga)|\b\d{1,4} ?x (return|profit|milega|hoga|sure)", "high", "Promises to multiply your money",
     "Real investments don't promise to double money on a timetable."),
    (r"(send|deposit|transfer|pay)\b.{0,30}\b(usdt|crypto|btc|eth|bitcoin|money|amount|fee)|wallet address",
     "high", "Asks you to send money or crypto first", "Scammers ask for a deposit or a 'fee' before you can withdraw."),
    (r"(fee|tax|charge).{0,30}(withdraw|unlock|release)", "high", "Asks for a fee to withdraw",
     "A real platform never asks for an extra payment to release your own money."),
    (r"seed phrase|recovery phrase|secret phrase|private key|12 words|24 words", "high",
     "Mentions your seed phrase or private key", "Never share or type your seed phrase anywhere. Anyone with it can take everything."),
    (r"(customer|technical) support|support team|binance team|kucoin team|account (will be )?(blocked|suspended|frozen)|kyc (update|pending|expired)",
     "high", "Pretends to be the exchange or support", "Exchanges don't message you first on WhatsApp/Telegram about blocks or KYC."),
    # Whole words and job context only: "multitasking" or "finish the task" is not a task scam (review 1 Dec).
    (r"\bpart[- ]?time (job|work|income|earning)|\b(online|daily|simple|easy|paid|prepaid) tasks?\b|"
     r"\btasks?\b.{0,40}\b(earn|commission|income|salary|paid|reward|profit)|like and earn|rating job|review job|"
     r"work from home",
     "high", "Looks like a 'task' job scam", "Task scams pay small amounts first, then ask you to 'invest' to unlock bigger tasks."),
    (r"(sebi|rbi).{0,20}(approved|registered|guarantee)", "high", "Claims SEBI/RBI approval for crypto",
     "Crypto schemes in India are not SEBI or RBI approved. This claim is false."),
    (r"only today|last chance|limited (slots|seats|time|offer|period)|offer ends|hurry|within \d+ ?(hours|hrs|minutes)|ends tonight|"
     r"sirf aaj|aaj hi\b|aaj raat|jaldi (karo|kar|lo|le|se)|abhi (le|kharid|buy|join|lo)|last mauka|der mat|time kam hai",
     "medium", "Rushes you", "Pressure to act fast stops you from checking. Real chances don't vanish in hours."),
    (r"telegram|vip group|signal group|whatsapp group|join (our|my|the) group|premium group",
     "medium", "Pulls you into a private group", "Pump-and-dump and fake-signal groups run on Telegram and WhatsApp."),
    (r"\b(100|1000)x\b|next (bitcoin|shiba|pepe)|to the moon|moon ?shot|gem alert|\bpump(s|ing|ed)?\b", "medium",
     "Hype words", "Hype like '100x' or 'next Bitcoin' is used to sell tokens to late buyers."),
    (r"inside (news|info|tip)|insider|andar ki (khabar|news|baat)|admin ne bola|sure call|confirmed call|"
     r"pump (aa raha|hone wala|is coming)", "medium", "Claims inside information",
     "Nobody has a sure tip. 'Inside news' is how people dumping a coin find buyers."),
    (r"(dm|message|contact) me|inbox me|call me", "low", "Asks you to contact them privately",
     "Moving the chat private keeps others from warning you."),
]


class XRayIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)


def classify(q: str) -> str:
    s = q.strip()
    if EVM_RE.match(s) or (SOL_RE.match(s) and any(ch.isdigit() for ch in s) and len(s) >= 32):
        return "coin"
    if " " not in s and URL_RE.fullmatch(s) and "." in s and not re.fullmatch(r"[A-Za-z]{2,10}", s):
        return "link"
    if len(s.split()) >= 4 or len(s) > 40:
        return "message"
    return "coin"


def _flag(title: str, detail: str, severity: str, decisive: bool = False) -> dict:
    """decisive: on its own this means likely scam (e.g. a site posing as a real exchange), whatever else is seen."""
    f = {"title": title, "detail": detail, "severity": severity}
    if decisive:
        f["decisive"] = True
    return f


# Coins whose price runs on hype and memes rather than use. CoinGecko's categories catch most ("Meme", "Dog-Themed",
# "Frog-Themed" …); this list covers the big ones when categories aren't available.
MEME_SYMBOLS = {"DOGE", "SHIB", "PEPE", "WIF", "BONK", "FLOKI", "TRUMP", "BRETT", "POPCAT", "MOG", "BOME", "NEIRO",
                "MEW", "TURBO", "PNUT", "GOAT", "FARTCOIN", "SPX", "MOODENG", "DOGS", "BABYDOGE", "PENGU"}


def is_meme(c: dict) -> bool:
    cats = " ".join(str(x) for x in (c.get("categories") or [])).lower()
    return "meme" in cats or (str(c.get("symbol") or "").upper() in MEME_SYMBOLS)


UNKNOWN_SITE = "Not a crypto site we know"
DATA_SITE = "This site lists every coin, scams included"
DATA_SITE_DETAIL = ("Anyone can launch a token and it shows up here within minutes. Being on this site says nothing "
                    "about the coin. Paste the coin's contract address, or a link to its own page, to check the coin.")
TEAM_CONTROLS = "The team controls the token's code"
NOT_FOUND = "Not found on major price trackers"
NOT_RANKED = "Not ranked by market size"
LOOKUP_FAILED = "Couldn't confirm which coin this is"
SCAN_FAILED = "Couldn't finish the safety scan"
NOT_ON_EXCHANGES = "Not on Binance or KuCoin"
# A token we can't tie to a ranked coin is never "Looks safe", however clean its contract scan (Day 1 test, 4 Dec:
# the PEPE address from the box's own example scored 29, "safe", while the coin lookup was rate-limited).
UNIDENTIFIED = {NOT_FOUND, NOT_RANKED, LOOKUP_FAILED}


def copied_brand(host: str) -> Optional[str]:
    """The brand a non-official host uses by name: 'binance-bonus.com', 'kucoinrewards.io', 'secure.metamaskwallet.io'.

    The name must be a whole part of the address (between dots or hyphens) or start or end one. Only long brands that
    aren't everyday words may sit inside a part: 'getbinancebonus.com' is caught, but 'bookxpress.in' and
    'lookxyz.com' no longer count as copying OKX (review 1 Dec: both were 'likely scam')."""
    tokens: list[str] = []
    for label in host.lower().split("."):
        tokens.append(label.replace("-", ""))
        tokens.extend(p for p in label.split("-") if p)
    for t in tokens:
        if t in BRAND_ALIASES:
            return BRAND_ALIASES[t]
    for b in sorted(BRANDS, key=lambda x: (-len(x), x)):     # longest first, same answer every run
        for t in tokens:
            if t == b or t.startswith(b) or t.endswith(b):
                return b
            if len(b) >= 7 and b not in COMMON_WORDS and b in t:
                return b
    return None


def link_flags(url: str) -> tuple[list[dict], list[str]]:
    red, green = [], []
    u = url if "://" in url else "https://" + url
    p = urlparse(u)
    host = (p.hostname or "").lower().rstrip(".")
    path = (p.path or "") + "?" + (p.query or "")
    if url.lower().startswith("http://"):
        red.append(_flag("Not a secure (https) link", "Login or wallet pages without https are unsafe.", "medium"))
    try:
        ipaddress.ip_address(host)
        red.append(_flag("Link is a bare IP address", "Real exchanges use their own domain name, not a number.", "high"))
    except ValueError:
        pass
    if "xn--" in host:
        red.append(_flag("Disguised letters in the address", "This uses look-alike characters to copy a real site's name.", "high", decisive=True))
    root = ".".join(host.split(".")[-2:]) if host.count(".") >= 1 else host
    legit = any(host == d or host.endswith("." + d) for d in LEGIT_DOMAINS)
    data_site = any(host == d or host.endswith("." + d) for d in DATA_SITES)
    if legit:
        green.append(f"Official domain ({root})")
    elif data_site:
        # A coin-list page with a token in it gets the token's scan in run_xray instead (Day 2 QA, 5 Dec: a pump.fun
        # or dexscreener link on its own was "Looks safe 15, this looks like an official site").
        red.append(_flag(DATA_SITE, DATA_SITE_DETAIL, "low"))
    else:
        copied = copied_brand(host)
        if copied:
            red.append(_flag(f"Copies the name '{copied}' but isn't the real site",
                             f"The real {BRAND_NAMES.get(copied, copied.title())} site is not {host}. "
                             "Look-alike sites steal logins and wallets.", "high", decisive=True))
        elif lookalike_brand(host):
            b = lookalike_brand(host)
            red.append(_flag(f"Spelled almost like '{b}' but isn't the real site",
                             f"{host} swaps or drops a letter to look like {BRAND_NAMES.get(b, b.title())}. "
                             "Look-alike sites steal logins and wallets.", "high", decisive=True))
        elif host and not any(f["severity"] == "high" for f in red):
            red.append(_flag(UNKNOWN_SITE,
                             "We only recognise the main exchanges, wallets and price sites. Check who runs this site "
                             "before you log in, pay or connect a wallet.", "low"))
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in ODD_TLDS and not legit:
        red.append(_flag(f"Unusual ending (.{tld})", "Cheap domain endings like this are common for short-lived scam sites.", "medium"))
    if host in SHORTENERS or root in SHORTENERS:
        red.append(_flag("Short link or chat invite", "You can't see where this leads; group invites are where pump schemes run.", "medium"))
    words = [w for w in LINK_WORDS if w in (host + path).lower()]
    if words and not legit:
        red.append(_flag(f"Bait words in the link ({', '.join(words[:3])})",
                         "'Claim', 'airdrop', 'verify wallet' links are the usual way wallets get drained.", "high"))
    return red, green


SEND_FIRST = "Asks you to send money or crypto first"
PAY_TO_RECEIVE = "Asks you to pay to get your tokens"
# Day 2 slide 22, rule 1: "If someone asks for money to release your free tokens, it is a scam." Fake airdrop
# messages ask for "0.05 SOL gas to release tokens" or "a fee to unlock your reward" (Day 2 QA, 5 Dec: risky 50).
_PAY_TO_RECEIVE = re.compile(
    # a fee or gas to release / unlock / activate (one sentence)
    r"\b(fee|fees|gas|tax|charge|charges)\b[^.!?\n]{0,40}\b(release|unlock|activate)"
    # paying or sending to release / unlock / activate (either order, one sentence)
    r"|\b(pay|send|deposit|transfer)\b[^.!?\n]{0,60}\b(to|for|and)\s+(release|unlock|activate)\b"
    r"|\b(release|unlock|activate)\b[^.!?\n]{0,40}\b(pay|send|deposit|transfer)\b"
    # a fee or gas to receive or claim the airdrop, tokens or reward
    r"|\b(fee|fees|gas)\b[^.!?\n]{0,40}\b(receive|claim|get)\s+(your |the |free )?(tokens?|rewards?|airdrops?|coins?)\b"
    # Hinglish: "fee pay karo aur tokens receive karo"
    r"|\b(fee|gas|charge)\b[^.!?\n]{0,25}\b(pay|bhejo|jama)\b[^.!?\n]{0,40}\b(receive|milenge|milega|release|unlock|claim)")
_CONNECT_WALLET = re.compile(r"connect (your |ur |the )?wallet|wallet ?connect|(sync|validate|verify|link) (your |ur )?wallet")
CONNECT_ON_CLAIM = "Asks you to connect your wallet on a claim site"
CLAIM_WORDS = ("airdrop", "claim", "giveaway", "reward", "bonus", "free-crypto", "unlock", "validate", "verify",
               "wallet-sync", "restore", "rectify", "connect-wallet", "walletconnect", "drop")


def _claim_link(url: str) -> bool:
    """A link to a claim-style page ("jup-airdrop-claim.com", "x.io/claim") on a site that isn't an official one."""
    p = urlparse(url if "://" in url else "https://" + url)
    host = (p.hostname or "").lower().rstrip(".")
    if not host or any(host == d or host.endswith("." + d) for d in LEGIT_DOMAINS):
        return False
    return any(w in (host + (p.path or "")).lower() for w in CLAIM_WORDS)
RETURN_PROMISES = {"Promises guaranteed returns", "Promises a fixed % every day/week/month", "Promises to multiply your money"}


def message_flags(text: str) -> tuple[list[dict], list[str]]:
    red, green = [], []
    t = text.lower()
    for rx, sev, title, detail in MSG_RULES:
        try:
            if re.search(rx, t):
                red.append(_flag(title, detail, sev))
        except re.error:
            continue
    for m in URL_RE.findall(text):
        if "." in m and not re.fullmatch(r"\d+(\.\d+)+", m):
            r, _ = link_flags(m)
            for f in r:
                f["title"] = f"Link: {f['title']}"
            red.extend(r)
    # "Send us crypto and we'll double it" is the classic giveaway scam: asking for money first together with a
    # promised return is decisive on its own (QA 10 Nov: "send 0.1 BTC to double it" was only risky 45).
    if _PAY_TO_RECEIVE.search(t):
        red.append(_flag(PAY_TO_RECEIVE, "A real airdrop never asks you to pay to release, unlock or receive your "
                         "tokens. Asking for a 'gas fee' or 'release fee' first is the most common airdrop scam.",
                         "high", decisive=True))
    if _CONNECT_WALLET.search(t) and any(_claim_link(m) for m in URL_RE.findall(text)):
        red.append(_flag(CONNECT_ON_CLAIM, "Connecting your wallet to a fake claim page lets it take your coins. Open "
                         "an airdrop only from the project's official site.", "high", decisive=True))
    titles = {f["title"] for f in red}
    if SEND_FIRST in titles and titles & RETURN_PROMISES:
        for f in red:
            if f["title"] == SEND_FIRST:
                f["decisive"] = True
    if not red:
        green.append("No common scam lines found")
    return red, green


EVM_CHAIN_IDS = {"ethereum": "1", "binance-smart-chain": "56", "bsc": "56", "base": "8453", "polygon-pos": "137",
                 "arbitrum-one": "42161"}
CHAIN_NAMES = {"1": "ethereum", "56": "binance-smart-chain", "8453": "base", "137": "polygon-pos", "42161": "arbitrum-one"}
# A token no price tracker knows: try the chains WhatsApp tips use most (BNB Chain first), not only Ethereum.
PROBE_CHAINS = ("56", "1", "8453")
# Exchanges big enough that "it trades there" means you can sell it (GoPlus `is_in_cex.cex_list` names, lower case).
MAJOR_CEX = {"binance", "kucoin", "coinbase", "okx", "bybit", "kraken", "upbit", "bithumb"}


def _short(addr: Optional[str]) -> Optional[str]:
    return f"{addr[:6]}…{addr[-4:]}" if addr and len(addr) > 12 else addr


def _pct(v) -> Optional[float]:
    try:
        return float(v) * 100
    except (TypeError, ValueError):
        return None


class ScanBusy(RuntimeError):
    """The contract scan refused to answer (rate limit). Not the same as "nothing known about this token"."""


SCAN_RETRY_S = 2.0


async def _goplus_get(c: httpx.AsyncClient, url: str, params: dict) -> dict:
    """`result` of one call. Over its limit it answers HTTP 200 with code 4029 and no result, which used to read as
    "no warnings" (27 Dec). Wait and ask once more, then say the scan didn't finish. Code 2 = partial data, usable."""
    import asyncio
    for last in (False, True):
        r = await c.get(url, params=params)
        r.raise_for_status()
        body = r.json() or {}
        if body.get("result") or str(body.get("code")) in ("1", "2"):
            return body.get("result") or {}
        if last or str(body.get("code")) != "4029":
            raise ScanBusy(f"code {body.get('code')}")
        await asyncio.sleep(SCAN_RETRY_S)
    return {}


async def _goplus_raw(chain: Optional[str], contract: str, unlisted: bool) -> tuple[dict, Optional[str]]:
    """(token_security row, chain id) from GoPlus; ({}, None) when nothing is found."""
    async with httpx.AsyncClient(timeout=10) as c:
        if EVM_RE.match(contract):
            known = EVM_CHAIN_IDS.get(chain or "")
            tries = [known] if known and not unlisted else list(dict.fromkeys([known or "1", *PROBE_CHAINS]))
            for cid in tries:
                res = await _goplus_get(c, f"https://api.gopluslabs.io/api/v1/token_security/{cid}",
                                        {"contract_addresses": contract.lower()})
                d = res.get(contract.lower()) or {}
                if d:
                    return d, cid
            return {}, None
        res = await _goplus_get(c, "https://api.gopluslabs.io/api/v1/solana/token_security", {"contract_addresses": contract})
        d = res.get(contract) or {}
        return d, ("solana" if d else None)


def _fake_goplus(contract: str) -> dict:
    from market.fake import _rng
    r = _rng("goplus", contract.lower())
    top = r.randint(20, 90)
    return {"is_honeypot": "1" if r.random() < 0.35 else "0", "is_mintable": "1" if r.random() < 0.5 else "0",
            "is_open_source": "1", "holder_count": str(r.randint(40, 5000)),
            "creator_address": "0x" + "%040x" % r.getrandbits(160), "creator_percent": str(r.uniform(0, 0.3)),
            "holders": [{"address": "0x" + "%040x" % r.getrandbits(160), "percent": str(top / 1000), "is_locked": 0}
                        for _ in range(10)]}


def traded_on(d: dict, listed_on: Optional[list[str]] = None) -> list[str]:
    """Big exchanges where this exact token trades: our Binance/KuCoin lists (passed in, only for coins a price tracker
    ranks, so a copycat with the same ticker doesn't count) plus the exchanges GoPlus lists for this contract."""
    out = list(listed_on or [])
    cex = d.get("is_in_cex") or {}
    if isinstance(cex, dict) and str(cex.get("listed")) == "1":
        for x in cex.get("cex_list") or []:
            if str(x).lower() in MAJOR_CEX and str(x).lower() not in {o.lower() for o in out}:
                out.append(str(x))
    return out


def _exchanges(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def read_goplus(d: dict, listed_on: Optional[list[str]] = None) -> tuple[list[dict], list[str], dict]:
    """Red flags, good signs and the three answers the scam check promises: who made it, who holds it, can you sell it.

    The scan is built for new tokens on decentralised exchanges. Established project tokens, game tokens most of all
    (SAND, AXS, ILV, PIXEL …), keep admin roles in their code to run their apps, and their treasuries, staking
    contracts and exchange wallets hold most of the supply. GoPlus reads SAND as a honeypot that the owner can edit,
    so X-Ray called The Sandbox "likely scam" (3 Dec). When the token trades on a big exchange, those readings are
    shown as a medium "team controls" warning instead of a scam sign: you can sell it there."""
    red, green = [], []
    facts: dict = {"creator": _short(d.get("creator_address") or ((d.get("creators") or [{}])[0] or {}).get("address")),
                   "holders": None, "top10_pct": None, "creator_pct": None, "can_sell": None}
    solana = "freezable" in d or "mintable" in d and isinstance(d.get("mintable"), dict)
    st = lambda k: (d.get(k) or {}).get("status") if isinstance(d.get(k), dict) else d.get(k)   # noqa: E731
    blocked = str(d.get("is_honeypot")) == "1" or str(d.get("cannot_sell_all")) == "1" or str(d.get("non_transferable")) == "1"
    edits = str(d.get("owner_change_balance")) == "1" or str(st("balance_mutable_authority")) == "1"
    venues = traded_on(d, listed_on)
    facts["traded_on"] = venues
    if venues and (blocked or edits):
        where = _exchanges(venues)
        red.append(_flag(TEAM_CONTROLS,
                         "The safety scan found admin powers: the project can move or block tokens. Game and app tokens "
                         f"often have these to run their platform. It trades on {where}, so you can sell it there, but "
                         "you are trusting the team more than with Bitcoin.", "medium"))
        facts["can_sell"] = True
        green.append(f"You can sell it on {where}")
    elif blocked:
        red.append(_flag("Contract can block selling (honeypot)", "Security scan says you may be able to buy but not sell.", "high"))
        facts["can_sell"] = False
    elif solana and str(st("freezable")) == "1":
        red.append(_flag("Creator can freeze your tokens", "The creator can lock your wallet's tokens so you can't sell them.", "high"))
        facts["can_sell"] = False
    elif str(d.get("is_honeypot")) == "0" or solana:
        facts["can_sell"] = True
        green.append("You can sell it: no sell block found")
    if str(st("is_mintable") if not solana else st("mintable")) == "1":
        red.append(_flag("Creator can mint more tokens", "New tokens can be printed, which dilutes holders.", "medium"))
    if edits and not venues:
        red.append(_flag("Owner can change balances", "The creator can edit wallets' balances.", "high"))
    if str(d.get("is_open_source")) == "0":
        red.append(_flag("Code is hidden", "The token's code isn't published, so nobody can check what it does.", "medium"))
    for k in ("buy_tax", "sell_tax"):
        try:
            if float(d.get(k) or 0) > 0.1:
                red.append(_flag(f"High {k.replace('_', ' ')} ({float(d[k]) * 100:.0f}%)", "A big cut is taken on every trade.", "medium"))
        except (TypeError, ValueError):
            pass
    cp = _pct(d.get("creator_percent"))
    if cp is not None:
        facts["creator_pct"] = round(cp, 1)
        if cp > 5:
            red.append(_flag(f"Creator still holds {cp:.0f}%", "The person who made it can sell a big pile on buyers.", "high"))
    try:
        facts["holders"] = int(float(d.get("holder_count"))) if d.get("holder_count") not in (None, "") else None
    except (TypeError, ValueError):
        pass
    if facts["holders"] is not None and facts["holders"] < 100:
        red.append(_flag(f"Only {facts['holders']} wallets hold it", "Almost nobody owns this token yet.", "high"))
    # Burned or locked tokens can't be sold, so they don't count as "a few wallets that can dump" (QA 2 Dec: CAKE showed 95%).
    live = [h for h in (d.get("holders") or [])
            if str(h.get("address") or h.get("account") or "").lower() not in BURN_WALLETS and not h.get("is_locked")]
    try:
        top = sum(float(h.get("percent") or 0) for h in live[:10]) * 100
        if live:
            facts["top10_pct"] = round(top, 1)
            if top > 50 and venues:
                red.append(_flag(f"Top 10 wallets hold {top:.0f}%",
                                 "Much of it sits with the project's treasury, staking contracts or exchange wallets. When "
                                 "they sell or release tokens, the price can fall.", "high"))
            elif top > 50:
                red.append(_flag(f"Top 10 wallets hold {top:.0f}%", "A few holders can dump on everyone else.", "high"))
            else:
                green.append(f"Spread out: the top 10 wallets hold {top:.0f}%")
    except (TypeError, ValueError):
        pass
    return red, green, facts


async def goplus_scan(chain: Optional[str], contract: Optional[str], unlisted: bool = False,
                      listed_on: Optional[list[str]] = None) -> tuple[list[dict], list[str], Optional[dict]]:
    if not contract:
        return [], [], None
    mode = vendor_mode("goplus")
    if mode == "off":
        return [], [], None
    if mode == "fake":
        d, cid = _fake_goplus(contract), None
    else:
        try:
            # By contract, so "PEPE", "pepe coin" and its address share one scan (a failed one isn't kept).
            d, cid = await market._cached(f"scan:{chain}:{contract.lower() if contract.startswith('0x') else contract}", 600,
                                        lambda: _goplus_raw(chain, contract, unlisted))
        except Exception:  # noqa: BLE001
            return [], [], {"scan_failed": True}
    if not d:
        return [], [], None
    red, green, facts = read_goplus(d, listed_on)
    facts.update(token_checks.owner_facts(d, contract), chain_id=cid)
    return red, green, facts


async def goplus_flags(chain: Optional[str], contract: Optional[str]) -> list[dict]:
    return (await goplus_scan(chain, contract))[0]


def coin_query(q: str) -> str:
    """'$PEPE' → 'PEPE', 'pepe coin' → 'pepe', 'Shiba Inu token' → 'Shiba Inu'."""
    q = q.strip().lstrip("$#").rstrip("?!.,;:").strip()          # "Bitcoin?" (Day 1 test: not found)
    q2 = re.sub(r"\s+(coin|token|crypto)$", "", q, flags=re.I).strip()
    return q2 or q


async def coin_flags(q: str) -> tuple[list[dict], list[str], Optional[dict]]:
    red, green = [], []
    try:
        c = await market.search(coin_query(q))
    except Exception:  # noqa: BLE001
        addr = q.strip()
        if not (EVM_RE.match(addr) or (SOL_RE.match(addr) and not addr.isalpha())):
            raise HTTPException(status_code=503, detail={"code": "data_unavailable", "msg": "Coin data isn't reachable right now. Try again."})
        # Price sites busy: a contract can still get the security scan, which is what matters for an unknown token.
        # We don't know whether it is listed, so say that (not "unranked") and don't cache the answer (run_xray).
        c = {"symbol": None, "name": None, "contract": addr, "chain": None, "unlisted": True, "lookup_failed": True}
    if not c:
        red.append(_flag(NOT_FOUND, "It may be fake, a typo, or too new to be tracked. Be very careful.", "high"))
        return red, green, None
    if c.get("lookup_failed"):
        red.append(_flag(LOOKUP_FAILED, "Price sites were busy, so we couldn't check whether this is a listed coin. "
                         "The safety scan below still ran. Check again in a minute.", "medium"))
    elif c.get("unlisted") or not c.get("rank"):
        red.append(_flag(NOT_RANKED, "Unranked tokens are tiny or unverified — easy to manipulate.", "high"))
    rank = c.get("rank")
    if is_meme(c):
        red.append(_flag("Meme coin", "Its price runs on hype and social media, not on use. Meme coins often fall 80–90% "
                         "after a run, even big ones.", "medium"))
    if rank and rank <= 20:
        green.append(f"Top {rank} coin by market size")
    elif rank and rank <= 100:
        green.append(f"Ranked #{rank} by market size")
    mcap, vol = c.get("market_cap_usd") or 0, c.get("volume_24h_usd") or 0
    if mcap and mcap < 1_000_000:
        red.append(_flag("Very small (under $1 million)", "Tiny coins can be pumped and dumped by a few wallets.", "high"))
    elif mcap and mcap < 50_000_000:
        red.append(_flag("Small coin (under $50 million)", "Small coins swing hard and can go to near zero.", "medium"))
    if mcap and vol / mcap > 1.5:
        red.append(_flag("Trading far above its size", "Daily trading is bigger than the whole coin — typical of a pump.", "medium"))
    elif mcap and vol / mcap < 0.002:
        red.append(_flag("Very thin trading", "Few buyers means you may not be able to sell at a fair price.", "medium"))
    ch = c.get("change_24h")
    if ch is not None and ch > 50:
        red.append(_flag(f"Already up {ch:.0f}% in a day", "Buying after a big pump is how people buy the top.", "medium"))
    elif ch is not None and ch < -40:
        red.append(_flag(f"Down {abs(ch):.0f}% in a day", "A crash this size often means insiders are selling.", "high"))
    g = c.get("genesis_date")
    if g:
        try:
            age = (date.today() - date.fromisoformat(g[:10])).days
            c["age_days"] = age
            if age < 30:
                red.append(_flag(f"Brand new ({age} days old)", "Most new tokens lose most of their value in the first months.", "high"))
            elif age < 90:
                red.append(_flag(f"New coin ({age} days old)", "Less than 3 months of trading. Many new coins fall sharply after listing.", "medium"))
            elif age < 180:
                red.append(_flag(f"Young coin ({age} days old)", "No track record through a bad market yet.", "low"))
            elif age > 1500:
                green.append("Has survived more than one market cycle")
        except ValueError:
            pass
    sym = c.get("symbol")
    listed_on: list[str] = []
    if sym:
        try:
            on_b = sym in await market.listings("binance")
            on_k = sym in await market.listings("kucoin")
            # Only when both lists loaded (a failed lookup raises), and never for the top 20, whose tickers can differ
            # between price sites and exchanges (4 Dec QA: Pi Network, #90 and on neither, was "Looks safe").
            if not (on_b or on_k) and rank and rank > 20:
                red.append(_flag(NOT_ON_EXCHANGES, "The exchanges you'll use don't list it, so it is harder to buy, "
                                 "sell or check.", "low"))
            if on_b and on_k:
                green.append("Listed on both Binance and KuCoin")
            elif on_b or on_k:
                green.append(f"Listed on {'Binance' if on_b else 'KuCoin'}")
            # Only a coin a price tracker ranks: an unranked token can share a ticker with a real one.
            listed_on = [n for n, on in (("Binance", on_b), ("KuCoin", on_k)) if on] if rank else []
        except Exception:  # noqa: BLE001
            pass
    contract, sec = c.get("contract"), None
    if contract:
        unlisted = bool(c.get("unlisted"))
        cid = "solana" if not EVM_RE.match(contract) else None if unlisted else EVM_CHAIN_IDS.get(c.get("chain") or "", "other")

        def scan(found: Optional[str]):
            # An unlisted token's chain comes from where it trades, which saves asking the scan chain by chain.
            name = CHAIN_NAMES.get(found or "") if unlisted and found != "solana" else None
            return goplus_scan(name or c.get("chain"), contract, unlisted and not name, listed_on)
        r2, g2, sec, more = await token_checks.gather(contract, cid, scan)
        failed = bool((sec or {}).get("scan_failed"))
        if sec or any(v is not None for v in more.values()):
            sec = {**(sec or {}), **{k: v for k, v in more.items() if v is not None}}
            sec.setdefault("traded_on", list(listed_on))       # the scan failed, but we know the exchanges
            token_checks.apply(r2, g2, sec, ranked=bool(rank), has_age=c.get("age_days") is not None)
        if (sec or {}).get("pool_failed"):
            c["pool_failed"] = True                            # shown in the scan card; the answer isn't kept
        if failed:
            c["scan_failed"] = True
            r2.append(_flag(SCAN_FAILED, "We couldn't check who controls this token or whether selling can be blocked. "
                            "Check again in a minute.", "low"))
        red.extend(r2)
        green.extend(g2)
        if sec:
            c["security"] = sec
    # Ranked and trading on a big exchange: may be risky, but not a scam (score_of caps it at "risky").
    c["established"] = bool(rank) and bool(listed_on or (sec or {}).get("traded_on"))
    return red, green, c


def score_of(red: list[dict], green: list[str], rank: Optional[int] = None,
             established: bool = False) -> tuple[int, str]:
    w = {"high": 30, "medium": 15, "low": 5}
    s = 15 + sum(w[f["severity"]] for f in red) - 8 * len(green)
    if rank and rank <= 10:
        s = min(s, 25)
    elif any(f["title"].startswith(("Brand new", "New coin")) for f in red):
        s = max(s, 30)                     # a coin under 3 months old is never shown as "safe"
    if any(f["title"] == "Meme coin" for f in red):
        s = max(s, 35)                     # a meme coin is never "Looks safe", even in the top 10 (QA 10 Nov: Pepe)
    if any(f["title"] in (UNKNOWN_SITE, DATA_SITE) for f in red):
        s = max(s, 30)                     # a site we don't know is never "Looks safe" (QA 10 Nov), nor a coin list (5 Dec)
    if any(f["title"] in UNIDENTIFIED for f in red):
        s = max(s, 30)                     # a token we can't tie to a ranked coin is never "Looks safe" (4 Dec)
    if any(f["title"] == SCAN_FAILED for f in red) and not established and not (rank and rank <= 10):
        s = max(s, 30)                     # not fully checked: never "Looks safe" (27 Dec)
    if any(f["title"] == NOT_ON_EXCHANGES or f["title"].startswith(("Small coin", "Very small")) for f in red):
        s = max(s, 30)                     # small, or on neither exchange: never "Looks safe" (4 Dec: Pi, Hamster Kombat)
    if any(f["title"] == TEAM_CONTROLS for f in red) and not (rank and rank <= 10):
        s = max(s, 30)                     # admin powers over holders' tokens: never "Looks safe" (top 10, e.g. USDT, exempt)
    if established:
        s = min(s, 59)                     # ranked and on a big exchange: "risky" at worst, never "likely scam" (3 Dec: SAND)
    if any(f.get("decisive") for f in red):
        s = max(s, 75)                     # a site posing as a real exchange is a likely scam (QA: blnance.com)
    s = max(0, min(100, s))
    return s, ("safe" if s < 30 else "risky" if s < 60 else "likely_scam")


def _fake_headline(kind: str, label: str, red: list[dict], coin: Optional[dict]) -> dict:
    name = (coin or {}).get("name") or "This"
    if kind == "coin":
        head = {"safe": f"{name} is an established coin — still volatile, but not a scam signal.",
                "risky": f"{name} carries real risk: {red[0]['title'].lower() if red else 'small and volatile'}.",
                "likely_scam": f"Stay away: {red[0]['title'].lower() if red else 'too many warning signs'}."}[label]
    elif kind == "link" and coin:
        head = {"safe": f"{name} looks established, but the link is only a price page. Check the coin, not the site.",
                "risky": f"Careful: {red[0]['title'].lower() if red else 'this token carries real risk'}.",
                "unknown": "We couldn't check this token. Don't buy it until you can.",
                "likely_scam": f"Stay away: {red[0]['title'].lower() if red else 'too many warning signs'}."}[label]
    elif kind == "link" and any(f["title"] == DATA_SITE for f in red):
        head = {"unknown": "This page lists coins, scams included. Check the coin itself, not the site.",
                "safe": "This page lists coins, scams included. Check the coin itself, not the site.",
                "risky": "Be careful with this link — check the address letter by letter.",
                "likely_scam": "Don't open this link or connect a wallet to it."}[label]
    elif kind == "link":
        unknown = any(f["title"] == UNKNOWN_SITE for f in red) and not any(f["severity"] != "low" for f in red)
        head = {"unknown": "We don't know this site. Don't log in, pay or connect a wallet until you've checked who runs it.",
                "safe": "This looks like an official site. Still type the address yourself instead of clicking.",
                "risky": ("We don't know this site. Don't log in, pay or connect a wallet until you've checked who runs it."
                          if unknown else "Be careful with this link — check the address letter by letter."),
                "likely_scam": "Don't open this link or connect a wallet to it."}[label]
    else:
        head = {"safe": "No common scam lines here — still never send money to someone you met online.",
                "risky": "This message has warning signs. Don't send money or click links in it.",
                "likely_scam": "This reads like a scam. Don't reply, don't pay, don't share codes."}[label]
    what = (coin or {}).get("description") or ("A small token with no clear product we could verify."
                                                if coin and not coin.get("rank") else None)
    return {"headline": head, "what_it_does": what}


def _count(n: Optional[float]) -> Optional[str]:
    """21000000 → '21 million', 1.2e11 → '120 billion' (how the slides say it)."""
    if n is None:
        return None
    n = float(n)
    units = ((1e12, "trillion"), (1e9, "billion"), (1e6, "million"))
    for k, (size, word) in enumerate(units):
        if n >= size:
            v = n / size
            if k and round(v) >= 1000:                            # 999.6 million is "1 billion", not "1000 million"
                return f"1 {units[k - 1][1]}"
            return f"{v:.0f} {word}" if v >= 100 or v.is_integer() else f"{v:.1f} {word}".replace(".0 ", " ")
    return f"{n:,.0f}"


def _usd(v: float) -> str:
    """$86,620 · $1.57 · $0.0000020 (never 2.03e-06)."""
    import math
    if v >= 1000:
        return f"${v:,.0f}"
    if v >= 1:
        return f"${v:,.2f}"
    if v <= 0:
        return "$0"
    decimals = min(12, -math.floor(math.log10(v)) + 2)
    return f"${v:.{decimals}f}"


def supply_check(c: dict) -> Optional[dict]:
    circ, mx, total = c.get("circulating_supply"), c.get("max_supply"), c.get("total_supply")
    sec = c.get("security") or {}
    sym = c.get("symbol") or "coins"
    if mx:
        pct = (circ / mx * 100) if circ else None
        line = (f"Only {_count(mx)} {sym} can ever exist. About {_count(circ)} ({pct:.0f}%) are out today."
                if pct is not None else f"Only {_count(mx)} {sym} can ever exist.")
        return {"capped": True, "max": mx, "circulating": circ, "line": line + " No more can be made after that."}
    if circ or total:
        line = f"No fixed limit. About {_count(circ or total)} {sym} exist today, and more can be created."
        return {"capped": False, "max": None, "circulating": circ or total, "line": line}
    if sec and not sec.get("scan_failed"):
        return {"capped": None, "max": None, "circulating": None,
                "line": "Price sites don't track this token's supply. The safety scan says whether its creator can print more."}
    return None


async def holders_check(c: dict, green: list[str]) -> Optional[dict]:
    """Check 3 · Who is buying: listed companies (bitcoin, ethereum), else where it trades and how spread out it is."""
    cid = c.get("id")
    if cid not in ("bitcoin", "ethereum") and (c.get("rank") or 999) <= 3:     # an unranked "BTC" token is not Bitcoin
        cid = {"BTC": "bitcoin", "ETH": "ethereum"}.get(c.get("symbol") or "", cid)
    t = await market.public_treasury(cid) if cid else None
    if t and t.get("total_holdings"):
        names = ", ".join(x["name"] for x in t.get("companies") or [] if x.get("name"))
        line = (f"{t['count']} listed companies hold about {_count(t['total_holdings'])} {c.get('symbol')} "
                f"({t['pct_of_supply']:.1f}% of all of it).") + (f" The biggest: {names}." if names else "")
        return {"kind": "companies", "line": line, "companies": t.get("companies") or []}
    sec = c.get("security") or {}
    if sec.get("holders") is not None:
        line = f"{sec['holders']:,} wallets hold it." + (f" The top 10 hold {sec['top10_pct']:.0f}%." if sec.get("top10_pct") is not None else "")
        return {"kind": "wallets", "line": line}
    listed = next((g for g in green if g.startswith("Listed on")), None)
    if listed:
        untracked = "" if cid in ("bitcoin", "ethereum") else " Price sites don't track big holders for this coin."
        return {"kind": "exchanges", "line": f"{listed}, so anyone there can buy it.{untracked}"}
    return {"kind": "unknown", "line": "No record of big holders for this coin, and it isn't on Binance or KuCoin."}


async def chart_check(c: dict) -> Optional[dict]:
    """Check 4 · What is the chart saying: the 30-day trend and the 90-day high and low as levels to watch.
    Prices come from Binance/KuCoin's own feeds (no CoinGecko calls), so only ranked coins: an unranked token's ticker
    on an exchange may be a different coin."""
    sym, rank = c.get("symbol"), c.get("rank")
    if not sym or not rank or sym in market.STABLES:
        return None
    rows = await market.exchange_daily(sym, 90)
    closes = [px for _, px in rows if px]
    if len(closes) < 31:
        return None
    now, month_ago = closes[-1], closes[-31]
    change = (now / month_ago - 1) * 100 if month_ago else 0.0
    trend = "up" if change > 5 else "down" if change < -5 else "sideways"
    hi, lo = max(closes), min(closes)
    words = {"up": "Going up", "down": "Going down", "sideways": "Moving sideways"}[trend]
    line = (f"{words} over the last 30 days ({change:+.0f}%). Levels to watch: the 90-day low near "
            f"{_usd(lo)} and the 90-day high near {_usd(hi)}.")
    return {"trend": trend, "change_30d": round(change, 1), "low_90d": smart_round(lo), "high_90d": smart_round(hi),
            "line": line}


# A forwarded tip usually names its token: a contract address, or a $TICKER.
_CONTRACT_IN_TEXT = re.compile(r"(?<![A-Za-z0-9])(0x[a-fA-F0-9]{40}|[1-9A-HJ-NP-Za-km-z]{32,44})(?![A-Za-z0-9])")
_CASHTAG = re.compile(r"(?<![A-Za-z0-9$])\$([A-Za-z][A-Za-z0-9]{1,9})\b")


# Token pages whose address is the token itself (not a trading pair, as on dexscreener).
_TOKEN_PAGE = re.compile(r"(?:pump\.fun/(?:coin/)?|solscan\.io/token/|birdeye\.so/token/|solana\.fm/address/|"
                         r"explorer\.solana\.com/address/|jup\.ag/swap/[A-Za-z0-9]+-)([1-9A-HJ-NP-Za-km-z]{32,44})(?![A-Za-z0-9])",
                         re.I)


# Pages whose address is a trading pair: the token is looked up with dexscreener's free API (pair_token). Solana pair
# addresses appear in lower case in dexscreener links, so any letters are accepted.
_PAIR_PAGE = re.compile(r"dexscreener\.com/([a-z0-9-]+)/(0x[a-fA-F0-9]{40}|[A-Za-z0-9]{32,44})(?![A-Za-z0-9])", re.I)


def token_in_message(text: str) -> Optional[str]:
    urls = " ".join(URL_RE.findall(text))
    page = _TOKEN_PAGE.search(urls)
    if page and not re.search(r"0x[a-fA-F0-9]{40}", text):
        return page.group(1)
    pairs = {m.group(2).lower() for m in _PAIR_PAGE.finditer(urls)}
    for m in _CONTRACT_IN_TEXT.finditer(text):
        tok = m.group(1)
        if tok.lower() in pairs:           # a pair contract is not the token: scanning it would describe the pool
            continue
        if tok.startswith("0x") or (any(ch.isdigit() for ch in tok) and not tok.isalpha() and tok not in urls):
            return tok
    m = _CASHTAG.search(text)
    return m.group(1).upper() if m else None


async def pair_token(text: str) -> Optional[str]:
    """The token a dexscreener link is about. Its address is a trading pair (or sometimes the token itself), so ask
    dexscreener's public API which token it trades. None when there's no such link, in fake mode, or on any error."""
    m = _PAIR_PAGE.search(" ".join(URL_RE.findall(text)))
    if not m or vendor_mode("market") != "live":
        return None
    chain, addr = m.group(1).lower(), m.group(2)
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(f"https://api.dexscreener.com/latest/dex/pairs/{chain}/{addr}")
            pairs = (r.json() or {}).get("pairs") or []
            if pairs:
                return (pairs[0].get("baseToken") or {}).get("address") or None
            r = await c.get(f"https://api.dexscreener.com/tokens/v1/{chain}/{addr}")
            rows = r.json() if r.status_code == 200 else []
            for row in rows if isinstance(rows, list) else []:
                for side in ("baseToken", "quoteToken"):
                    a = (row.get(side) or {}).get("address") or ""
                    if a.lower() == addr.lower():
                        return a
    except Exception:  # noqa: BLE001 — a lookup failure only means the link is judged on its own
        return None
    return None


async def _scan_token(token: str, red: list[dict], green: list[str]) -> tuple[list[dict], list[str], Optional[dict]]:
    """Add a token's coin X-Ray (who made it, who holds it, can you sell) to a tip's or a link's own flags."""
    try:
        r2, g2, coin = await coin_flags(token)
    except HTTPException:                  # price data busy: still judge the message or link itself
        r2, g2, coin = [], [], None
    for f in r2:
        f["about"] = "token"
    red = red + r2
    green = [g for g in green if g != "No common scam lines found"] + g2 if red else green + g2
    return red, green, coin


# Words around a coin in a beginner's question: "Is Bitcoin safe?", "XRP kaisa hai", "bitcoin le lu kya",
# "Should I buy Solana now" (Day 1 test, 3 Dec: these searched for the whole sentence or were read as a WhatsApp tip).
QUESTION_WORDS = set("""is it its this safe scam real fake a an the should i we buy sell invest investing in into now today
what whats about how kaisa kaisi kaise hai hain kya le lu lun lena leni chahiye karu karna abhi ke ka ki bare baare mein me
my tell check xray x-ray please pls bro bhai sir future good bad investment price prediction will go up down coin coins
token crypto to for or worth legit right time hold kharid kharidu kharidun kharidoon kharide kharidein kharidna
kharidni kharido lelu lena sahi thik theek accha acha kare karen karein karo hoga lagau lagaun lagana paisa""".split())


async def coin_in_question(q: str) -> Optional[str]:
    """The coin a short question is about, when everything else in it is question words and what is left is a coin
    people know (top 250 by name or ticker, a known name, or a near spelling). None otherwise."""
    words = re.findall(r"[A-Za-z0-9$.]+", q)
    if not words or len(words) > 8:
        return None
    left = [w.lstrip("$") for w in words if w.lower().strip(".") not in QUESTION_WORDS]
    if not left or len(left) > 2 or len(left) == len(words):
        return None
    cand = " ".join(left).strip(".")
    try:
        rows = await market.top_rows()
    except Exception:  # noqa: BLE001
        return None
    if market.match_row(cand, rows) or market.NAME_IDS.get(cand.lower()) or market.fuzzy_row(cand, rows):
        return cand
    return None


async def run_xray(query: str) -> dict:
    q = query.strip()
    kind = classify(q)
    coin = None
    if kind != "link" and not (kind == "message" and message_flags(q)[0]) and not token_in_message(q):
        about = await coin_in_question(q)
        if about:                          # a question about one coin gets that coin's X-Ray
            kind, q = "coin", about
    if kind in ("link", "message"):
        red, green = link_flags(q) if kind == "link" else message_flags(q)
        # Day 2 demo (slide 15): the tip's or link's token gets the same scan as a coin X-Ray. A token page such as
        # pump.fun/coin/<mint> or dexscreener.com/<chain>/<pair> is about that token, not about the site.
        token = token_in_message(q) or await pair_token(q)
        if token:
            red = [f for f in red if f["title"] not in (DATA_SITE, f"Link: {DATA_SITE}")]
            red, green, coin = await _scan_token(token, red, green)
    else:
        red, green, coin = await coin_flags(q)
    # A message that names Bitcoin is still judged on the message: only a plain coin check gets the top-10 cap.
    # (an established coin named in a scammy message is still judged on the message)
    score, label = score_of(red, green, (coin or {}).get("rank") if kind == "coin" else None,
                            bool((coin or {}).get("established")) and kind == "coin")
    if kind == "link" and red and all(f["title"] in (UNKNOWN_SITE, DATA_SITE) for f in red):
        label = "unknown"                  # nothing wrong found, but not a site we know: "Unknown site", not "Risky"
    red.sort(key=lambda f: {"high": 0, "medium": 1, "low": 2}[f["severity"]])
    sys = ("You explain crypto risk to Indian beginners in plain, calm English. One short sentence for `headline` "
           "(the answer first). For coins, `what_it_does` in two plain sentences, no hype, no price prediction, "
           "no buy/sell advice.")
    prompt = (f"Kind: {kind}\nInput: {q[:600]}\nLabel decided by rules: {label} (risk {score}/100)\n"
              f"Red flags: {[f['title'] for f in red]}\nGood signs: {green}\n"
              f"Coin data: {({k: coin.get(k) for k in ('name', 'symbol', 'rank', 'market_cap_usd', 'description')} if coin else None)}\n"
              'Return {"headline": str, "what_it_does": str|null}.')
    try:
        ai = await llm.complete_json(task="xray", system=sys, prompt=prompt,
                                     fake=lambda: _fake_headline(kind, label, red, coin))
    except llm.LLMError:
        ai = _fake_headline(kind, label, red, coin)
    out = {"kind": kind, "query": q[:300], "label": label, "score": score, "headline": ai.get("headline"),
           "red_flags": red, "green_flags": green, "coin": None, "what_it_does": None, "verdict": None,
           "disclaimer": DISCLAIMER, "partial": bool(coin and (coin.get("lookup_failed") or coin.get("scan_failed")
                                             or coin.get("pool_failed")))}
    if coin:
        out["coin"] = {"symbol": coin.get("symbol"), "name": coin.get("name"), "rank": coin.get("rank"),
                       "price_usd": smart_round(coin.get("price_usd")), "market_cap_usd": coin.get("market_cap_usd"),
                       "volume_24h_usd": coin.get("volume_24h_usd"), "change_24h": coin.get("change_24h"),
                       "age_days": coin.get("age_days"), "chain": coin.get("chain"), "contract": coin.get("contract"),
                       "security": coin.get("security")}
        out["what_it_does"] = ai.get("what_it_does")
        # The four checks from the workshop (Day 1 slide 54): what it does, supply, who is buying, the chart.
        out["checks"] = {"what_it_does": ai.get("what_it_does"), "supply": supply_check(coin),
                         "holders": await holders_check(coin, green), "chart": await chart_check(coin)}
        from features.verdicts import latest_verdict
        if coin.get("symbol"):
            out["verdict"] = await latest_verdict(db(), coin["symbol"], details=False)
    return out


async def cached_xray(query: str) -> dict:
    """Same query within 10 minutes → same answer, computed once (single-flight). In a webinar hundreds of
    people paste the same coin or the same viral tip at once; this keeps it to one market lookup + one AI call."""
    import copy

    import market
    key = "xray:" + " ".join(query.strip().lower().split())[:300]
    out = await market._cached(key, int(os.environ.get("XRAY_CACHE_SECONDS", "600") or 600), lambda: run_xray(query))
    if out.get("partial"):
        # Made while price sites were busy: answer the people waiting on it, but let the next check try again
        # instead of serving the half-checked answer for 10 minutes.
        market._cache.pop(key, None)
    return copy.deepcopy(out)


def anon_visitors_per_ip_day() -> int:
    """Logged-out visitors on one network that may run an X-Ray each day. ANON_XRAY_NOCOOKIE_PER_IP_DAY is the
    older name (it used to cover only requests without a cookie)."""
    for name in ("ANON_XRAY_VISITORS_PER_IP_DAY", "ANON_XRAY_NOCOOKIE_PER_IP_DAY"):
        try:
            v = (os.environ.get(name) or "").strip()
            if v:
                return max(0, int(v))
        except ValueError:
            continue
    return 30


@router.post("/xray")
async def xray(body: XRayIn, request: Request, response: Response):
    if not body.query.strip():
        raise HTTPException(status_code=400, detail={"code": "empty", "msg": "Type a coin name, link or message to check."})
    user = await optional_user(request)
    anon = events.ensure_anon_cookie(request, response)
    taken: list[str] = []                  # anonymous buckets this request used, given back if the check fails
    if user:
        usage = await plans.consume(db(), user, "xray")
    else:
        per_day = (await appsettings.get(db()))["anon_xray_per_day"]
        from accounts.routes import client_ip
        ip = client_ip(request)
        try:
            if per_day > 0 and not await plans.anon_used(db(), f"a:{anon}", "xray"):
                # A visitor's first check of the day also counts against their network. Visitor cookies cost nothing
                # to get (any page view, POST /api/events, or this endpoint hands one out), so a per-cookie allowance
                # alone let a script take a fresh cookie before every check (review 1 Dec; the 10 Nov fix only
                # covered requests with no cookie). This caps how many logged-out visitors on one network can check
                # per day.
                await plans.anon_consume(db(), f"visitors:{ip}", "xray", anon_visitors_per_ip_day())
                taken.append(f"visitors:{ip}")
            usage = await plans.anon_consume(db(), f"a:{anon}", "xray", per_day)
            taken.append(f"a:{anon}")
            # Per-IP backstop only (CGNAT: many visitors share one carrier IP — see OTP_MAX_PER_IP_HOUR).
            ip_cap = int(os.environ.get("ANON_XRAY_PER_IP_DAY", "1000") or 1000)
            await plans.anon_consume(db(), f"ip:{ip}", "xray", ip_cap)
            taken.append(f"ip:{ip}")
        except HTTPException:
            for k in taken:                # a later cap said no: don't keep the earlier buckets' uses either
                await plans.anon_refund(db(), k, "xray")
            raise
    try:
        out = await cached_xray(body.query)
    except HTTPException:
        # "Coin data isn't reachable, try again": the member or visitor got no answer, so the check isn't used up.
        # (Day 1 test, 4 Dec: a visitor's one free check went on a busy-CoinGecko error, and "try again" then said
        # the free check was used.)
        if user:
            await plans.refund(db(), user, "xray")
        for k in taken:
            await plans.anon_refund(db(), k, "xray")
        raise
    out["usage"] = usage
    await events.track(db(), "xray_run", user_id=str(user["_id"]) if user else None, anon_id=anon,
                       props={"kind": out["kind"], "label": out["label"], "anon": not user})
    if user:
        await db().xray_checks.insert_one({"user_id": str(user["_id"]), "query": out["query"], "kind": out["kind"],
                                           "label": out["label"], "score": out["score"], "at": utcnow()})
    return out


@router.get("/xray/history")
async def history(user: dict = Depends(user_dep())):
    rows = db().xray_checks.find({"user_id": str(user["_id"])}).sort("at", -1).limit(30)
    return {"items": [{"query": r["query"], "kind": r["kind"], "label": r["label"], "score": r["score"], "at": iso(r["at"])}
                      async for r in rows]}


# --- Warm-up before a live session ---------------------------------------------------------------------------------
# The coins the workshop decks X-Ray on stage or name on a slide (Day 1: the big five, the meme list, the coins
# "with higher potential"; Day 2: KCS). Run daily at 19:15 IST, before the 8 pm sessions: each coin's details land in
# the shared Mongo cache, so the first hundred people to X-Ray "Bitcoin" don't all wait on CoinGecko.
# Day 2 coins first (Jupiter airdrop story, the Pixels demo, KuCoin's KCS, Magic Eden, game tokens, the DOGE/LINK/ADA
# homework): on 4 Dec the job ran out of time before JUP and PIXEL, which were last in the list (Day 2 QA, 5 Dec).
WARM_QUERIES = ["JUP", "Jupiter", "PIXEL", "Pixels", "KCS", "Magic Eden", "SAND", "AXS", "DOGE", "LINK", "ADA",
                "Bitcoin", "Ethereum", "Solana", "XRP", "BNB", "TRX", "TON",
                "BONK", "PENGU", "FLOKI", "BRETT", "WIF", "SPX6900", "FARTCOIN", "GRIFFAIN", "MOBY",
                "ZK", "MANTA", "Scroll", "Linea", "LayerZero", "PEPE", "SHIB"]
WARM_BUDGET_S = 150          # Admin › Jobs "Run now" waits for the answer, so keep it under a few minutes


async def job_warm(ctx) -> dict:
    import asyncio
    import time as _t
    t0, warmed, failed = _t.time(), [], []
    for q in WARM_QUERIES:
        if _t.time() - t0 > WARM_BUDGET_S:
            failed.append(f"{q} (out of time)")
            continue
        t = _t.time()
        try:
            r = await cached_xray(q)
            (warmed if r.get("coin") else failed).append(q)
        except Exception:  # noqa: BLE001
            failed.append(q)
        if _t.time() - t > 0.5:            # it called CoinGecko: stay inside the free per-minute budget
            await asyncio.sleep(4)
    return {"warmed": len(warmed), "failed": failed, "seconds": round(_t.time() - t0)}
