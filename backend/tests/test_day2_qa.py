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


# ---------------------------------------------------------------- Plan split by risk + real paper trading ----
PLAN = {"goal_name": "2x", "target_inr": 1_000_000, "lump_sum_inr": 50_000, "monthly_inr": 10_000, "years": 5}


def test_each_risk_level_has_its_own_four_part_split(client):
    qa_login(client)
    got = {}
    for risk in ("safe", "moderate", "aggressive"):
        p = client.post("/api/plan", json={**PLAN, "risk": risk}).json()
        got[risk] = p
        assert sum(x["pct"] for x in p["parts"]) == 100
        assert sum(a["pct"] for a in p["allocation"]) == next(x["pct"] for x in p["parts"] if x["key"] == "base")
    split = {r: [x["pct"] for x in got[r]["parts"]] for r in got}
    assert split["safe"] == [55, 38, 5, 2] and split["moderate"] == [50, 35, 10, 5] and split["aggressive"] == [45, 30, 20, 5]
    assert len({tuple(v) for v in split.values()}) == 3


def test_paper_start_puts_all_four_parts_to_work_with_fees(client):
    qa_login(client)
    p = client.post("/api/plan", json={**PLAN, "risk": "aggressive"}).json()
    d = client.post("/api/paper/start", json={"plan_id": p["id"]}).json()
    parts = {x["key"]: x["value_inr"] for x in d["parts"]}
    assert abs(parts["trading"] - 20_000) < 1 and d["cash_inr"] == 20_000.0
    assert 29_900 < parts["income"] <= 30_000 and 44_900 < parts["base"] <= 45_000 and 4_990 < parts["meme"] <= 5_000
    assert d["bench"] and d["bench"]["symbol"] == "BTC"
    assert abs(d["fees_inr"] - (45_000 + 6_000 + 5_000 + 15_000) * 0.001) < 0.01   # coins + KCS + memes + SOL; USDT is free
    assert d["unrealised_inr"] < 0 and d["realised_inr"] == 0                        # the buy fee shows, like an exchange
    assert all(t["fee_inr"] >= 0 for t in d["trades"]) and d["ticks"]


def test_staking_rewards_accrue_and_redeem_back_to_cash(client, mdb):
    from datetime import timedelta
    qa_login(client)
    p = client.post("/api/plan", json={**PLAN, "risk": "moderate"}).json()
    client.post("/api/paper/start", json={"plan_id": p["id"]})
    doc = run(mdb.paper.find_one({"plan_id": p["id"]}))
    uid = doc["_id"]
    back = doc["earn"]["USDT-earn"]["since"] - timedelta(days=365)
    run(mdb.paper.update_one({"_id": uid}, {"$set": {"earn.USDT-earn.since": back}}))
    e = next(x for x in client.get("/api/paper").json()["earn"] if x["key"] == "USDT-earn")
    assert abs(e["reward_qty"] / e["principal_qty"] - 0.05) < 1e-4                 # a year at 5%
    cash0 = client.get("/api/paper").json()["cash_inr"]
    after = client.post("/api/paper/earn/USDT-earn/redeem").json()
    assert not any(x["key"] == "USDT-earn" for x in after["earn"])
    assert abs(after["cash_inr"] - cash0 - e["value_inr"]) < 1 and after["realised_inr"] > 0
    assert client.post("/api/paper/earn/USDT-earn/redeem").status_code == 404


def test_trade_minimum_and_missing_small_coin_price(client, monkeypatch):
    from features import paper
    qa_login(client)
    p = client.post("/api/plan", json={**PLAN, "risk": "moderate"}).json()
    assert client.post("/api/paper/trade", json={"symbol": "BTC", "side": "buy", "amount_inr": 50}).status_code == 400
    real = paper._prices_inr

    async def no_pengu(syms):
        return {k: v for k, v in (await real(syms)).items() if k != "PENGU"}
    monkeypatch.setattr(paper, "_prices_inr", no_pengu)
    d = client.post("/api/paper/start", json={"plan_id": p["id"]}).json()
    assert "PENGU" not in {x["symbol"] for x in d["positions"]}
    assert abs(d["cash_inr"] - (10_000 + 5_000 / 3)) < 1                              # its slice stays as cash


# ---------------------------------------------------------------- airdrops matched to the plan's risk ----
DROPS = [("Quiz drop", {"cost": "Free. Pass the quiz on KuCoin."}, "low"),
         ("Testnet drop", {"cost": "Free (test tokens)", "steps": [{"text": "Connect your wallet on the testnet"}]}, "medium"),
         ("Stake drop", {"cost": "Buy and stake at least 50 JUP"}, "high"),
         ("Team says low", {"cost": "Deposit 1 USDT", "risk": "low"}, "low"),
         ("Fee drop", {"cost": "Free to claim. Only a small Solana network fee.",
                       "steps": [{"text": "Connect your wallet and claim"}]}, "medium")]


def _add_drops(client):
    qa_login(client, role="admin")
    for name, extra, _ in DROPS:
        r = client.post("/api/admin/airdrops", json={"name": name, "status": "live", **extra})
        assert r.status_code in (200, 201), r.text
    by = {a["name"]: a for a in client.get("/api/admin/airdrops").json()["items"]}
    assert {n: by[n]["risk"] for n, _, _ in DROPS} == {n: want for n, _, want in DROPS}
    assert by["Team says low"]["risk_set"] == "low" and by["Quiz drop"]["risk_set"] is None


# Safe also sees a free testnet (wallet, never money), after the no-wallet ones, but not one with a network fee.
@pytest.mark.parametrize("risk,mine", [("safe", {"Quiz drop", "Team says low", "Testnet drop"}),
                                       ("moderate", {"Quiz drop", "Team says low", "Testnet drop", "Fee drop"}),
                                       ("aggressive", {"Quiz drop", "Team says low", "Testnet drop", "Fee drop", "Stake drop"})])
def test_airdrops_follow_the_plans_risk_level(client, risk, mine):
    _add_drops(client)
    client.post("/api/plan", json={**PLAN, "risk": risk})
    d = client.get("/api/airdrops").json()
    assert d["plan_risk"]["risk"] == risk
    names = [a["name"] for a in d["items"] if a["name"] in {n for n, _, _ in DROPS}]
    fits = {a["name"] for a in d["items"] if a["fits"] and a["name"] in names}
    assert fits == mine
    assert all(n in fits for n in names[:len(mine)])                    # matched ones come first
    if risk == "aggressive":
        assert names[0] == "Stake drop"                                 # bigger opportunities first
    if risk == "safe":
        assert names.index("Testnet drop") > max(names.index("Quiz drop"), names.index("Team says low"))


@pytest.mark.parametrize("cost,want", [("Free. Test tokens only, no real money.", True),
                                       ("Free. Paper money only. Sign in with a wallet (or Google/email).", True),
                                       ("Free to claim. Only a small Solana network fee.", False),
                                       ("Free, but trade 20 USDT first", False), ("Gas about $1", False), ("", False)])
def test_no_money_reads_the_cost_line(cost, want):
    from features.airdrops import no_money
    assert no_money({"cost": cost, "risk": "medium"}) is want
    assert no_money({"cost": cost, "risk": "low"}) is False


def test_airdrops_without_a_plan_show_everything(client):
    _add_drops(client)
    d = client.get("/api/airdrops").json()
    assert d["plan_risk"] is None and all(a["fits"] for a in d["items"])


def test_airdrops_follow_the_plan_paper_money_uses(client):
    _add_drops(client)
    safe = client.post("/api/plan", json={**PLAN, "risk": "safe"}).json()
    client.post("/api/plan", json={**PLAN, "risk": "aggressive"})          # newer plan
    assert client.get("/api/airdrops").json()["plan_risk"]["risk"] == "aggressive"
    client.post("/api/paper/start", json={"plan_id": safe["id"]})
    assert client.get("/api/airdrops").json()["plan_risk"]["risk"] == "safe"


# ---------------------------------------------------------------- 5 Dec live test on prod ----
def test_rupee_rate_tries_the_next_source_when_one_fails(monkeypatch):
    from crypto import fx

    class R:
        def __init__(self, d):
            self._d = d

        def json(self):
            return self._d

    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None):
            if "twelvedata" in url:
                return R({"code": 429, "message": "out of credits"})          # no "price": used to stop here
            if "coingecko" in url:
                raise RuntimeError("rate limited")
            return R({"rates": {"INR": 92.9}})
    monkeypatch.setenv("TWELVE_DATA_API_KEY", "k")
    monkeypatch.setattr(fx.httpx, "AsyncClient", C)
    assert run(fx._fetch()) == (92.9, "er_api")


def test_bitcoin_comparison_starts_from_a_rebalance(client, mdb):
    from datetime import timedelta
    from growth.clock import utcnow
    qa_login(client)
    p = client.post("/api/plan", json={**PLAN, "risk": "moderate"}).json()
    client.post("/api/paper/start", json={"plan_id": p["id"]})
    doc = run(mdb.paper.find_one({"plan_id": p["id"]}))
    # an account from November, worth ₹64,000 now, with no comparison yet
    run(mdb.paper.update_one({"_id": doc["_id"]}, {"$set": {"started_at": utcnow() - timedelta(days=25)},
                                                    "$unset": {"bench": ""}}))
    assert client.get("/api/paper").json()["bench"] is None
    run(mdb.paper.update_one({"_id": doc["_id"]}, {"$set": {"bench": {"btc_inr": 1.0}}}))   # early-5-Dec shape
    assert client.get("/api/paper").json()["bench"] is None                                 # not compared with ₹1 lakh
    after = client.post("/api/paper/rebalance").json()
    b = after["bench"]
    assert b and abs(b["base_inr"] - after["value_inr"]) < after["value_inr"] * 0.003 and abs(b["ahead_inr"]) < 300


def test_trades_sent_at_the_same_moment_are_all_kept(client, mdb, monkeypatch):
    """5 Dec live test: 6 trades at once were all answered 200 but only 2 were kept (each wrote back the account it
    had read). Simulate the clash: another write lands between our read and our write."""
    from features import paper
    qa_login(client)
    p = client.post("/api/plan", json={**PLAN, "risk": "aggressive"}).json()
    client.post("/api/paper/start", json={"plan_id": p["id"]})
    doc = run(mdb.paper.find_one({"plan_id": p["id"]}))
    real_save, hits = paper._save, {"n": 0}

    async def racing_save(d, **kw):
        if hits["n"] == 0:                                   # someone else's trade wins the race once
            hits["n"] += 1
            other = await mdb.paper.find_one({"_id": d["_id"]})
            other["cash_inr"] -= 1000
            other["trades"].append({"id": "OTHER", "side": "buy", "symbol": "ETH", "qty": 0.0, "inr": 999.0,
                                    "price_inr": 1.0, "note": "manual", "fee_inr": 1.0, "at": other["started_at"]})
            other["rev"] = int(other.get("rev") or 0) + 1
            await mdb.paper.replace_one({"_id": d["_id"]}, other)
        return await real_save(d, **kw)
    monkeypatch.setattr(paper, "_save", racing_save)
    cash0 = doc["cash_inr"]
    r = client.post("/api/paper/trade", json={"symbol": "SOL", "side": "buy", "amount_inr": 2000})
    assert r.status_code == 200
    got = run(mdb.paper.find_one({"_id": doc["_id"]}))
    assert abs(got["cash_inr"] - (cash0 - 1000 - 2000)) < 0.01                 # both kept
    assert any(t["id"] == "OTHER" for t in got["trades"]) and got["trades"][-1]["symbol"] == "SOL"
    s = client.post("/api/paper/trade", json={"symbol": "SOL", "side": "sell", "amount_inr": 500})
    assert s.status_code == 200 and run(mdb.paper.find_one({"_id": doc["_id"]}))["rev"] >= 3


# ---------------------------------------------------------------- 5 Dec: reset Paper Money on every account ----
def test_admin_resets_paper_money_on_every_account(client, mdb):
    ids = []
    for phone in ("+919800000101", "+919800000102"):
        qa_login(client, phone=phone)
        p = client.post("/api/plan", json={**PLAN, "risk": "moderate"}).json()
        client.post("/api/paper/start", json={"plan_id": p["id"]})
        client.post("/api/paper/trade", json={"symbol": "BTC", "side": "buy", "amount_inr": 1000})
        ids.append(p["id"])
    assert run(mdb.paper.count_documents({})) == 2
    qa_login(client, role="admin")
    assert client.post("/api/admin/paper/reset-all", json={"confirm": "reset"}).status_code == 400
    assert run(mdb.paper.count_documents({})) >= 1                       # nothing deleted without the exact words
    out = client.post("/api/admin/paper/reset-all", json={"confirm": "RESET ALL"}).json()
    assert out["accounts"] == 2 and out["trades"] >= 2 and out["plans"] == 2
    assert run(mdb.paper.count_documents({})) == 0 and run(mdb.paper_history.count_documents({})) == 0
    assert run(mdb.paper_ticks.count_documents({})) == 0
    assert run(mdb.crypto_plans.count_documents({"paper_started": True})) == 0
    assert run(mdb.crypto_plans.count_documents({"_id": {"$in": ids}})) == len(ids)     # plans kept
    assert run(mdb.admin_actions.count_documents({"action": "paper_reset_all"})) == 1


def test_member_cannot_reset_every_account(client):
    qa_login(client)
    assert client.post("/api/admin/paper/reset-all", json={"confirm": "RESET ALL"}).status_code in (401, 403)


# ---------------------------------------------------------------- 5 Dec: ticking a step kept the card in place ----
@pytest.mark.parametrize("risk", ["safe", "moderate", "aggressive"])
def test_ticking_a_step_returns_the_same_card_as_the_listing(client, risk):
    _add_drops(client)
    qa_login(client, role="admin")
    client.post("/api/admin/airdrops", json={"name": "Old drop", "status": "live", "deadline": "2026-01-01",
                                             "cost": "Free", "steps": [{"text": "Do it"}]})
    client.post("/api/plan", json={**PLAN, "risk": risk})
    before = {a["id"]: a for a in client.get("/api/airdrops").json()["items"]}
    ticked = 0
    for a in before.values():
        if not a["steps"]:
            continue
        ticked += 1
        sid = a["steps"][0]["id"]
        after = client.post(f"/api/airdrops/{a['id']}/steps/{sid}", json={"done": True}).json()
        assert after["fits"] == a["fits"] and after["status"] == a["status"], a["name"]
        assert sid in after["done_steps"]
        assert {k: v for k, v in after.items() if k != "done_steps"} == {k: v for k, v in a.items() if k != "done_steps"}
    assert ticked >= 3
    listed = {a["id"]: a for a in client.get("/api/airdrops").json()["items"]}
    assert {i: a["fits"] for i, a in listed.items()} == {i: a["fits"] for i, a in before.items()}
    assert next(a for a in listed.values() if a["name"] == "Old drop")["status"] == "ended"


# ---------------------------------------------------------------- 5 Dec: Airdrop Finder says when it scans next ----
def test_airdrops_say_when_the_next_scan_is(client, mdb):
    from datetime import datetime, timezone
    from growth.clock import IST
    qa_login(client)
    scan = client.get("/api/airdrops").json()["scan"]
    nxt = datetime.fromisoformat(scan["next_at"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    assert now < nxt <= now + timedelta(days=1, minutes=1)
    assert nxt.astimezone(IST).strftime("%H:%M") == "07:00" and scan["daily_at"] == "07:00"
    assert scan["last_at"] is None
    run(mdb.job_runs.insert_one({"_id": "r1", "name": "airdrops_auto", "at": now - timedelta(hours=3), "ok": True}))
    assert client.get("/api/airdrops").json()["scan"]["last_at"] is not None


def test_next_slot_for_each_kind_of_schedule():
    from datetime import datetime
    from growth.clock import IST
    from jobs.registry import next_slot
    at = datetime(2026, 12, 5, 20, 30, tzinfo=IST)
    assert next_slot(("daily", 7, 0), at) == datetime(2026, 12, 6, 7, 0, tzinfo=IST)
    assert next_slot(("daily", 7, 0), datetime(2026, 12, 5, 6, 59, tzinfo=IST)) == datetime(2026, 12, 5, 7, 0, tzinfo=IST)
    assert next_slot(("weekly", 0, 9, 0), at) == datetime(2026, 12, 7, 9, 0, tzinfo=IST)       # 5 Dec is a Saturday
    assert next_slot(("every", 60), at) == datetime(2026, 12, 5, 21, 30, tzinfo=IST)
