"""Binance is switched off while the server is in the US (HTTP 451); KuCoin carries Autopilot.
KuCoin deposits land in the Funding account but buys use the Trading account, so "not enough USDT" says how to fix it."""
from datetime import timedelta

from conftest import qa_login, run
from growth.clock import utcnow
from jobs.registry import Ctx


def test_switched_off_exchange_is_marked_unavailable_and_refused(client):
    from core import flags
    qa_login(client)
    flags._cache["values"] = {"VENUE_BINANCE_ENABLED": False}
    venues = {v["venue"]: v for v in client.get("/api/autopilot").json()["venues"]}
    assert venues["binance"]["available"] is False and venues["kucoin"]["available"] is True   # the page hides Binance
    r = client.post("/api/autopilot/link", json={"venue": "binance", "api_key": "goodkey1234", "api_secret": "secret12345"})
    assert r.status_code == 400 and "isn't available" in r.json()["detail"]["msg"]
    ok = client.post("/api/autopilot/link", json={"venue": "kucoin", "api_key": "goodkey1234", "api_secret": "secret12345",
                                                  "passphrase": "pp"})
    assert ok.status_code == 200 and ok.json()["linked"] is True


def test_short_usdt_on_kucoin_says_move_funding_to_trading(client, mdb):
    qa_login(client)
    client.post("/api/autopilot/link", json={"venue": "kucoin", "api_key": "goodkey1234", "api_secret": "secret12345",
                                             "passphrase": "pp"})
    big = client.post("/api/autopilot/plan", json={"venue": "kucoin", "coin": "BTC", "amount_inr": 900000}).json()
    run(mdb.dca_plans.update_many({}, {"$set": {"next_at": utcnow() - timedelta(minutes=1)}}))
    from features.autopilot import job_buys
    assert run(job_buys(Ctx(mdb, utcnow())))["failed"] == 1
    err = {x["id"]: x for x in client.get("/api/autopilot").json()["plans"]}[big["id"]]["last_error"]
    assert "Not enough USDT" in err and "Funding account to your Trading account" in err     # not cut off
    inbox = client.get("/api/inbox").json()["items"]
    assert any("Trading account" in (i.get("body") or i.get("text") or "") for i in inbox), inbox[:1]


def test_short_usdt_hint_per_exchange():
    from crypto.dca import short_usdt_hint
    assert "Trading account" in short_usdt_hint("kucoin")
    assert short_usdt_hint("binance") == "Top up on Binance."
