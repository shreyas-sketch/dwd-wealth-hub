"""Day 2 QA, 5 Dec 2026 (2X Alpha "A second income from crypto"): what slides 15, 21 and 22 show live.

- A fake airdrop tip that asks for "gas to release tokens" or a wallet connection on a claim site is a likely scam
  (slide 22, rule 1: "If someone asks for money to release your free tokens, it is a scam"). It was risky 50.
- A pump.fun or dexscreener link pasted on its own was "Looks safe 15, this looks like an official site". The link's
  token now gets the coin scan, and a coin-list page without a token is never "Looks safe".
- A team-listed airdrop past its last day showed "Live" next to "Ended <date>" and sorted to the top of the list.
"""
from datetime import timedelta

import pytest

from conftest import qa_login, run

FAKE_JUP = ("🎁 JUPITER AIRDROP SEASON 2 IS LIVE 🎁 Claim your free 5000 JUP now: https://jup-airdrop-claim.com "
            "Connect wallet and pay 0.05 SOL gas to release tokens")


def _xray(q):
    from features.xray import run_xray
    return run(run_xray(q))


def _titles(r):
    return {f["title"] for f in r["red_flags"]}


# ---------------------------------------------------------------- fake airdrop tips ----
def test_fake_jupiter_airdrop_is_likely_scam():
    r = _xray(FAKE_JUP)
    assert r["label"] == "likely_scam" and r["score"] >= 75
    t = _titles(r)
    assert "Asks you to pay to get your tokens" in t
    assert "Asks you to connect your wallet on a claim site" in t
    assert any("jupiter" in x.lower() for x in t)          # jup-airdrop-claim.com copies Jupiter's name


@pytest.mark.parametrize("text", [
    "Congratulations! You won 2000 USDT airdrop. Pay 25 USDT fee to unlock your reward.",
    "Your PIXEL tokens are ready. Send 0.02 BNB gas fee to release them to your wallet",
    "Airdrop reward pending: deposit 10 USDT to activate withdrawal",
    "Your tokens are locked. To release them, send 0.1 SOL to the address below",
    "Free airdrop! Bas 500 rupees fee pay karo aur tokens receive karo",
    "Pay a small gas fee to receive your tokens",
    "Send 10 USDT processing fee to claim your reward",
])
def test_paying_to_receive_tokens_is_likely_scam(text):
    r = _xray(text)
    assert r["label"] == "likely_scam", (text, _titles(r), r["score"])


@pytest.mark.parametrize("text", [
    "Jupiter is a big app on Solana. I did small swaps for a year and got an airdrop.",
    "Staking pays a yearly rate. Shark Fin returns your principal.",
    "You only pay small network fees when you swap on a new platform.",
    "Deposit USDT to receive a higher rate on Shark Fin",
    "Pay with UPI to buy USDT on P2P and receive it in your wallet",
    "Send 100 USDT to your KuCoin account to get started",
    "KuCoin GemPool: deposit KCS to receive the new token's airdrop",
    "Staking unlocks after 30 days; there is no fee to unstake early",
    "Hold KCS to receive free tokens from Hodler airdrops",
    "Gas fees on Solana are tiny, you can claim your JUP on jup.ag",
])
def test_honest_airdrop_talk_is_not_called_a_scam(text):
    assert _xray(text)["label"] != "likely_scam"


@pytest.mark.parametrize("text", ["Connect your wallet on https://play.pixels.xyz/earn and start farming",
                                  "Connect wallet on https://magiceden.io/claim to see your NFTs"])
def test_connect_wallet_on_a_game_or_official_page_is_not_decisive(text):
    assert "Asks you to connect your wallet on a claim site" not in _titles(_xray(text))


def test_connect_wallet_on_official_site_is_not_a_scam():
    r = _xray("Connect your wallet on https://jup.ag and do a small swap")
    assert "Asks you to connect your wallet on a claim site" not in _titles(r)
    assert r["label"] != "likely_scam"


@pytest.mark.parametrize("host,brand", [("jup-airdrop-claim.com", "jupiter"), ("jupiter-rewards.xyz", "jupiter"),
                                        ("magiceden-claim.io", "magiceden"), ("rnagiceden.io", "magiceden")])
def test_fake_jupiter_and_magic_eden_sites(host, brand):
    from features.xray import copied_brand, lookalike_brand
    assert (copied_brand(host) or lookalike_brand(host)) == brand


@pytest.mark.parametrize("host", ["jup.ag", "magiceden.io", "jupyter.org", "jumpstart.com"])
def test_real_sites_are_not_fakes(host):
    from features.xray import link_flags
    red, _ = link_flags(f"https://{host}")
    assert not any(f.get("decisive") for f in red), (host, red)


# ---------------------------------------------------------------- token links ----
POPCAT = "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr"


def test_pumpfun_link_alone_scans_its_token(client):
    r = _xray(f"https://pump.fun/coin/{POPCAT}")
    assert r["kind"] == "link"
    assert r["coin"] and r["coin"]["contract"] == POPCAT
    assert "This site lists every coin, scams included" not in _titles(r)


def test_coin_list_page_without_a_token_is_never_safe():
    r = _xray("https://dexscreener.com/solana")
    assert r["label"] == "unknown" and r["score"] >= 30
    assert "This site lists every coin, scams included" in _titles(r)


def test_dexscreener_pair_link_scans_the_pairs_token(client, monkeypatch):
    from features import xray
    seen = {}

    async def fake_pair(text):
        seen["text"] = text
        return POPCAT
    monkeypatch.setattr(xray, "pair_token", fake_pair)
    r = _xray("https://dexscreener.com/solana/frhb8l7y9qq41qzxyltc2nw8an1rjfllxrf2x9rwllmo")
    assert r["coin"] and r["coin"]["contract"] == POPCAT
    assert "dexscreener" in seen["text"]


def test_evm_pair_address_is_not_scanned_as_the_token():
    from features.xray import token_in_message
    pair = "0x16b9a82891338f9ba80e2d6970fdda79d1eb0dae"
    assert token_in_message(f"gem https://dexscreener.com/bsc/{pair} 100x") is None
    tok = "0x" + "ab" * 20
    assert token_in_message(f"gem https://dexscreener.com/bsc/{pair} contract {tok}") == tok


def test_pair_token_reads_dexscreener(monkeypatch):
    from features import xray

    class R:
        def __init__(self, data, code=200):
            self._d, self.status_code = data, code

        def json(self):
            return self._d

    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            if "/pairs/" in url:
                return R({"pairs": [{"baseToken": {"address": POPCAT}}]})
            return R([])
    monkeypatch.setattr(xray, "vendor_mode", lambda name: "live")
    monkeypatch.setattr(xray.httpx, "AsyncClient", C)
    assert run(xray.pair_token("look https://dexscreener.com/solana/frhb8l7y9qq41qzxyltc2nw8an1rjfllxrf2x9rwllmo")) == POPCAT
    assert run(xray.pair_token("no link here")) is None


# ---------------------------------------------------------------- airdrops past their last day ----
def test_team_airdrop_past_its_last_day_is_ended_and_listed_last(client):
    from growth.clock import IST, utcnow
    from state import db
    today = utcnow().astimezone(IST).date()
    qa_login(client, role="admin")
    for name, days in (("Old team drop", -2), ("Fresh team drop", 6), ("Ends today", 0)):
        r = client.post("/api/admin/airdrops", json={"name": name, "status": "live", "cost": "Only network fees",
                                                     "deadline": (today + timedelta(days=max(days, 0))).isoformat(),
                                                     "steps": [{"text": "Swap once."}]})
        assert r.status_code in (200, 201), r.text
        if days < 0:                   # the admin form may refuse past dates: age it in the database
            run(db().airdrops.update_one({"name": name}, {"$set": {"deadline": (today + timedelta(days=days)).isoformat()}}))
    rows = client.get("/api/airdrops").json()["items"]
    by = {a["name"]: a for a in rows}
    assert by["Old team drop"]["status"] == "ended"
    assert by["Fresh team drop"]["status"] == "live" and by["Ends today"]["status"] == "live"
    names = [a["name"] for a in rows]
    assert names.index("Old team drop") > names.index("Fresh team drop")
    assert all(a["status"] == "live" for a in rows[:names.index("Old team drop")])


# ---------------------------------------------------------------- warm-up order ----
def test_warmup_does_tonights_coins_first():
    """4 Dec: the warm-up ran out of time before JUP and PIXEL, which were last. Day 2 coins now come first."""
    from features.xray import WARM_QUERIES
    first = WARM_QUERIES[:8]
    for coin in ("JUP", "PIXEL", "KCS", "Magic Eden"):
        assert coin in first
    assert len(WARM_QUERIES) == len(set(WARM_QUERIES))
