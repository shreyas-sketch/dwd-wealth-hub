"""Feedback 30 Nov: the Airdrop page showed the same airdrop three times; Paper Money had no transaction history."""
from datetime import timedelta

from conftest import qa_login, run
from growth.clock import utcnow
from test_auto_content import _job, cand, fakes  # noqa: F401  (fixture re-used)


# ---------------------------------------------------------------- one listing per airdrop ----
async def test_reworded_airdrop_updates_the_listing_instead_of_adding_another(mdb, fakes, monkeypatch):
    r = await _job(mdb, monkeypatch, [cand()])
    assert r["added"] == ["Aster Season 3"]
    for name in ("Aster Airdrop", "ASTER Season 3 airdrop claim"):            # same coin, different wording each day
        r = await _job(mdb, monkeypatch, [cand(name=name)])
        assert r["added"] == [] and r["updated"] == 1
    assert await mdb.airdrops.count_documents({"hidden": {"$ne": True}}) == 1
    assert await mdb.inbox.count_documents({"user_id": "u1"}) == 1            # members alerted once


async def test_same_coin_twice_in_one_research_run_is_listed_once(mdb, fakes, monkeypatch):
    r = await _job(mdb, monkeypatch, [cand(), cand(name="Aster Airdrop"), cand(name="Aster S3")])
    assert r["added"] == ["Aster Season 3"] and r["updated"] == 2
    assert await mdb.airdrops.count_documents({}) == 1


async def test_startup_fix_hides_existing_repeats_and_keeps_the_most_used(mdb):
    from maintenance import hide_duplicate_airdrops
    now = utcnow()
    base = {"coin": "ASTER", "source": "auto", "status": "live", "steps": [], "hidden": False}
    await mdb.airdrops.insert_many([
        {**base, "_id": "a1", "name": "Aster Season 3", "updated_at": now - timedelta(days=2)},
        {**base, "_id": "a2", "name": "Aster Airdrop", "updated_at": now - timedelta(days=1)},
        {**base, "_id": "a3", "name": "Aster S3 claim", "updated_at": now},
        {**base, "_id": "b1", "coin": "BONK", "name": "Bonk Drop", "updated_at": now},
        {"_id": "t1", "coin": "JUP", "name": "Jupiter (team)", "source": "admin", "status": "live", "steps": []},
        {**base, "_id": "j1", "coin": "JUP", "name": "Jupiter Jupuary", "updated_at": now}])
    await mdb.airdrop_progress.insert_one({"_id": "u:a1", "user_id": "u", "airdrop_id": "a1", "done_steps": ["s1", "s2"]})
    assert await hide_duplicate_airdrops(mdb) == 3
    visible = {a["_id"] async for a in mdb.airdrops.find({"hidden": {"$ne": True}})}
    assert visible == {"a1", "b1", "t1"}            # a1: members' ticks; t1: the team's listing wins over j1
    assert (await mdb.airdrops.find_one({"_id": "a3"}))["duplicate_of"] == "a1"
    assert await mdb.airdrops.count_documents({}) == 6                            # hidden, never deleted
    assert await hide_duplicate_airdrops(mdb) == 0                               # safe to run on every deploy


# ---------------------------------------------------------------- Paper Money transaction history ----
def test_paper_money_shows_every_trade_like_an_exchange(client):
    qa_login(client)
    plan = client.post("/api/plan", json={"goal_name": "House", "target_inr": 1_000_000, "years": 5, "risk": "moderate",
                                          "monthly_inr": 10000}).json()
    pid = plan.get("id") or plan.get("plan", {}).get("id")
    assert client.post("/api/paper/start", json={"plan_id": pid}).status_code == 200
    first = client.get("/api/paper").json()["trades"]
    assert first and all(t["side"] == "buy" and t["source"] == "Plan start" for t in first)
    client.post("/api/paper/trade", json={"symbol": "DOGE", "side": "buy", "amount_inr": 2000})
    p = client.post("/api/paper/trade", json={"symbol": "DOGE", "side": "sell", "amount_inr": 1000}).json()
    t = p["trades"]
    assert [x["side"] for x in t[:2]] == ["sell", "buy"]                         # newest first
    sell, buy = t[0], t[1]
    assert sell["symbol"] == "DOGE" and sell["source"] == "Your trade" and sell["status"] == "filled"
    assert sell["id"].startswith("PM") and sell["id"] != buy["id"]
    assert abs(sell["amount_inr"] - 1000) < 1 and sell["qty"] > 0 and sell["price_inr"] > 0
    assert sell["pnl_inr"] is not None and buy["pnl_inr"] is None              # realised P&L on sells only
    assert abs(sell["qty"] * sell["price_inr"] - sell["amount_inr"]) < 1
    assert client.post("/api/paper/reset").json()["trades"] == []


def test_trades_saved_before_the_change_still_show(client, mdb):
    me = qa_login(client)["user"]
    run(mdb.paper.insert_one({"_id": me["id"], "start_inr": 100000, "cash_inr": 95000, "positions": {"BTC": {"qty": 0.0005, "cost_inr": 5000}},
                              "trades": [{"at": utcnow(), "symbol": "BTC", "side": "buy", "inr": 5000, "price_inr": 10_000_000,
                                          "note": "basket Bitcoin Core"}]}))
    t = client.get("/api/paper").json()["trades"]
    assert len(t) == 1 and t[0]["source"] == "Basket: Bitcoin Core"
    assert abs(t[0]["qty"] - 0.0005) < 1e-9 and t[0]["pnl_inr"] is None and t[0]["id"]


async def test_team_listing_hides_the_automatic_one_for_that_coin(mdb, fakes):
    from features.airdrops import AirdropIn, save
    base = {"coin": "ASTER", "source": "auto", "status": "live", "steps": [], "hidden": False}
    await mdb.airdrops.insert_many([{**base, "_id": "auto1", "name": "Aster Airdrop"},
                                    {**base, "_id": "bonk1", "coin": "BONK", "name": "Bonk Drop"}])
    # An ended listing from the team doesn't hide the live automatic one.
    await save(AirdropIn(name="Aster S1 (over)", coin="aster", status="ended"))
    assert (await mdb.airdrops.find_one({"_id": "auto1"}))["hidden"] is False
    team = await save(AirdropIn(name="Aster S3 (team)", coin="aster", status="live"))
    a = await mdb.airdrops.find_one({"_id": "auto1"})
    assert a["hidden"] is True and a["duplicate_of"] == team["id"]
    assert (await mdb.airdrops.find_one({"_id": "bonk1"}))["hidden"] is False   # other coins untouched


def test_realised_pnl_follows_the_price(client, monkeypatch):
    from features import paper
    qa_login(client)
    price = {"SOL": 10_000.0}

    async def prices(syms):
        return {s: price[s] for s in syms if s in price}
    monkeypatch.setattr(paper, "_prices_inr", prices)
    # 0.1% fee a side (5 Dec): ₹5,000 buys 0.4995 SOL at ₹10,000, and the ₹5 fee is part of what it cost.
    client.post("/api/paper/trade", json={"symbol": "SOL", "side": "buy", "amount_inr": 5000})
    price["SOL"] = 12_000.0
    t = client.post("/api/paper/trade", json={"symbol": "SOL", "side": "sell", "amount_inr": 3000}).json()["trades"][0]
    cost = 5000 * 0.25 / 0.4995
    assert abs(t["qty"] - 0.25) < 1e-9 and abs(t["pnl_inr"] - (3000 - 3 - cost)) < 0.01 and t["fee_inr"] == 3.0
    price["SOL"] = 8_000.0
    t = client.post("/api/paper/trade", json={"symbol": "SOL", "side": "sell", "amount_inr": 99999}).json()["trades"][0]
    left = 0.4995 - 0.25
    assert abs(t["qty"] - left) < 1e-9 and abs(t["pnl_inr"] - (left * 8000 * 0.999 - (5000 - cost))) < 0.01   # at a loss
