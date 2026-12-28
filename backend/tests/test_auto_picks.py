"""Monday Picks publish themselves once a week, never feature a Bearish coin and never replace the team's own set."""
from datetime import datetime, timedelta, timezone

import pytest
from conftest import qa_login, run

from features import verdicts as vf
from jobs.registry import Ctx

MON = datetime(2027, 1, 4, 0, 45, tzinfo=timezone.utc)      # Monday 06:15 IST
WK = "2027-01-04"


@pytest.fixture
def d(client):
    import state
    db = state.db()
    run(db.picks.delete_many({}))
    run(db.verdicts.delete_many({}))
    run(db.job_runs.delete_many({}))
    return db


def calls(d, now=MON, finished=True, **verdicts):
    day = now.astimezone(vf.IST).date().isoformat()
    for i, (sym, (v, conf)) in enumerate(verdicts.items(), 1):
        run(d.verdicts.insert_one({"_id": f"{day}:{sym}", "date": day, "symbol": sym, "name": sym, "rank": i, "verdict": v,
                                   "confidence": conf, "summary": "Mixed.", "chair": "Both sides are balanced.", "made_by": "ai",
                                   "changed_from": "Bearish" if v == "Neutral" else None,
                                   "indicators": {"chg7": 4.7, "chg30": -18.6}}))
    if finished:
        run(d.job_runs.insert_one({"_id": day, "name": "verdicts_daily", "ok": True, "at": now - timedelta(minutes=40)}))


def job(d, now=MON, manual=False):
    return run(vf.job_picks(Ctx(d, now, manual)))


def test_publishes_once_with_the_largest_neutral_coins_and_a_plain_note(client, d):
    calls(d, ADA=("Bearish", 77), BTC=("Neutral", 50), ETH=("Neutral", 55), SOL=("Neutral", 59))
    assert job(d) == {"status": "published", "week_of": WK, "coins": ["BTC", "ETH"]}
    assert job(d, MON + timedelta(days=1))["status"] == "kept"
    qa_login(client)
    got = client.get("/api/picks/monday").json()
    assert got["week_of"] == WK and got["picks"][0]["price_at_pick_usd"]
    assert got["note"] == "No coin is Bullish this week. These are large coins to watch, not a signal to buy."
    assert got["picks"][0]["reasoning"] == ("On Monday 4 Jan the daily call on BTC moved from Bearish to Neutral. The price was up 4.7% "
                                            "over 7 days and down 18.6% over 30 days. Both sides are balanced.")
    calls(d, MON + timedelta(days=2), finished=False, SOL=("Bullish", 70))         # one turns Bullish on Wednesday
    assert "No coin is Bullish" not in client.get("/api/picks/monday").json()["note"]


def test_bullish_first_and_no_note(client, d):
    calls(d, BTC=("Neutral", 59), ETH=("Bullish", 60), SOL=("Bullish", 72), XRP=("Bullish", 65))
    assert job(d)["coins"] == ["SOL", "XRP"]
    qa_login(client)
    assert client.get("/api/picks/monday").json()["note"] is None


def test_a_bearish_week_gives_one_pick_or_none(client, d):
    calls(d, BTC=("Bearish", 68), HYPE=("Neutral", 55))
    assert job(d)["coins"] == ["HYPE"]
    qa_login(client)
    assert client.get("/api/picks/monday").json()["note"].endswith("This is a large coin to watch, not a signal to buy.")
    nxt = MON + timedelta(days=7)
    calls(d, nxt, BTC=("Bearish", 68), ETH=("Bearish", 72))
    assert job(d, nxt)["coins"] == []
    got = client.get("/api/picks/monday").json()
    assert (got["week_of"], got["published"], got["picks"], got["note"]) == ("2027-01-11", True, [], None)


def test_waits_for_the_calls_then_catches_up(d):
    assert job(d)["status"] == "waiting"
    calls(d, finished=False, BTC=("Neutral", 55))
    assert job(d)["status"] == "waiting"                                  # the calls are still being made
    assert job(d, MON - timedelta(hours=2))["status"] == "waiting"        # Monday 04:15
    tue = MON + timedelta(days=1)
    calls(d, tue, BTC=("Neutral", 55))
    assert job(d, tue) == {"status": "published", "week_of": WK, "coins": ["BTC"]}


def test_the_teams_own_set_is_kept_and_rewording_keeps_the_price(client, d):
    calls(d, BTC=("Neutral", 55), ETH=("Neutral", 55))
    run(d.picks.insert_one({"_id": WK, "published": False, "picks": []}))
    assert job(d)["status"] == "kept" and run(d.picks.find_one({"_id": WK}))["published"] is False
    run(d.picks.replace_one({"_id": WK}, {"_id": WK, "published": True, "picks": [
        {"symbol": "BTC", "name": "Bitcoin", "verdict": "Neutral", "confidence": 55, "reasoning": "a", "price_at_pick_usd": 123.0}]}))
    qa_login(client, role="admin")
    p = client.post("/api/admin/picks", json={"week_of": WK, "published": True, "picks": [{"symbol": "BTC", "reasoning": "b"}]}).json()["picks"][0]
    assert (p["reasoning"], p["price_at_pick_usd"], p["verdict"]) == ("b", 123.0, "Neutral")
