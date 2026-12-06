from conftest import login, qa_login, run


def test_whatif_anonymous(client):
    r = client.post("/api/whatif", json={"monthly_inr": 5000, "coin": "BTC", "years": 5})
    assert r.status_code == 200
    d = r.json()
    assert d["invested_inr"] == 5000 * 60 and d["value_inr"] > 0
    assert len(d["series"]) == 61 and d["worst"]["start"] and "peak" in d["worst"]["note"]
    assert d["worst"]["return_pct"] <= d["return_pct"] + 1e-9 or d["worst"]["start"] == d["series"][0]["month"]


def test_xray_link_message_coin_contract(client):
    r = client.post("/api/xray", json={"query": "kucoin-support-login.xyz/verify"}).json()
    assert r["kind"] == "link" and r["label"] in ("risky", "likely_scam")
    assert any("kucoin" in f["title"].lower() for f in r["red_flags"])
    client.cookies.clear()
    r = client.post("/api/xray", json={"query": "Join our VIP Telegram group, guaranteed 3% daily returns, send USDT to start today only"}).json()
    assert r["kind"] == "message" and r["label"] == "likely_scam"
    client.cookies.clear()
    r = client.post("/api/xray", json={"query": "https://www.binance.com/en"}).json()
    assert r["label"] == "safe" and any("Official" in g for g in r["green_flags"])


def test_xray_coin_and_contract_logged_in(client):
    qa_login(client)
    r = client.post("/api/xray", json={"query": "Bitcoin"}).json()
    assert r["kind"] == "coin" and r["coin"]["symbol"] == "BTC" and r["label"] == "safe" and r["what_it_does"]
    r = client.post("/api/xray", json={"query": "0x1234567890abcdef1234567890abcdef12345678"}).json()
    assert r["kind"] == "coin" and r["label"] in ("risky", "likely_scam") and r["red_flags"]
    r = client.post("/api/xray", json={"query": "NOTACOINXYZ"}).json()
    assert r["label"] != "safe"
    h = client.get("/api/xray/history").json()["items"]
    assert len(h) == 3


def test_anon_xray_one_a_day(client):
    assert client.post("/api/xray", json={"query": "ETH"}).status_code == 200
    r = client.post("/api/xray", json={"query": "ETH"})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "limit" and r.json()["detail"]["signup"] is True


def test_public_pulse(client):
    d = client.get("/api/public/pulse").json()
    assert {c["symbol"] for c in d["coins"]} >= {"BTC", "ETH"}
    assert 0 <= d["cycle"]["position_pct"] <= 100 and d["cycle"]["phase"] and d["fear_greed"]["label"]


def test_verdicts_details_by_plan(seeded_client):
    c = seeded_client
    d = c.get("/api/verdicts/today").json()
    assert len(d["coins"]) == 10 and d["coins"][0]["bull"] is None
    assert any(v["changed_from"] for v in d["coins"])
    qa_login(c, plan="lite")
    d = c.get("/api/verdicts/today").json()
    assert d["coins"][0]["bull"] and d["coins"][0]["chair"]
    coin = c.get("/api/verdicts/coin/BTC").json()
    assert coin["verdict"]["symbol"] == "BTC" and coin["history"]


def test_forecast_debate_metered(client):
    qa_login(client, plan="lite")
    f = client.post("/api/verdicts/forecast", json={"symbol": "BTC", "horizon_days": 7}).json()
    assert len(f["path"]) == 7 and f["low_usd"] < f["expected_price_usd"] < f["high_usd"] and f["model"] == "statistical"
    assert f["usage"] == {"used": 1, "limit": 10, "period": "month"}
    d = client.post("/api/verdicts/debate", json={"symbol": "ETH"}).json()
    assert len(d["bull"]) == 3 and len(d["bear"]) == 3 and d["chair"]["verdict"] in ("Bullish", "Neutral", "Bearish")


def test_watchlist_and_verdict_change_alert(client, mdb):
    out = qa_login(client, plan="lite")
    assert client.post("/api/watchlist/btc").json()["symbols"] == ["BTC"]
    import asyncio
    from datetime import timedelta
    from growth.clock import utcnow, IST
    from jobs.registry import Ctx
    from features.verdicts import job_daily
    now = utcnow()
    run(job_daily(Ctx(mdb, now)))
    day = now.astimezone(IST).date().isoformat()
    v = run(mdb.verdicts.find_one({"_id": f"{day}:BTC"}))
    other = "Bullish" if v["verdict"] != "Bullish" else "Bearish"
    run(mdb.verdicts.update_one({"_id": v["_id"]}, {"$set": {"verdict": other, "date": (now - timedelta(days=1)).astimezone(IST).date().isoformat()},
                                 }))
    run(mdb.verdicts.delete_many({"date": day}))
    run(job_daily(Ctx(mdb, now)))
    inbox = client.get("/api/inbox").json()
    assert inbox["unread"] >= 1 and inbox["items"][0]["kind"] == "verdict_changed"
    client.post("/api/inbox/read-all")
    assert client.get("/api/inbox").json()["unread"] == 0
    assert client.delete("/api/watchlist/BTC").json()["symbols"] == []


def test_monday_picks(seeded_client):
    qa_login(seeded_client, plan="lite")
    d = seeded_client.get("/api/picks/monday").json()
    assert d["published"] and len(d["picks"]) == 2 and d["picks"][0]["change_pct"] is not None


def test_forecast_asks_for_at_most_a_year_and_a_failure_is_not_charged(client, monkeypatch):
    """6 Dec (Day 3): every forecast on the live site failed. It asked CoinGecko for 400 days of prices; free and
    demo keys give only 365 (400 is answered 401). Now it asks for 365, and a failure is a clear 503 that is refunded."""
    import market
    from features import verdicts
    asked = []
    real = market.history

    async def spy(sym, days):
        asked.append(days)
        return await real(sym, days)
    monkeypatch.setattr(market, "history", spy)
    qa_login(client, plan="lite")
    f = client.post("/api/verdicts/forecast", json={"symbol": "ETH", "horizon_days": 30}).json()
    assert len(f["path"]) == 30 and asked and max(asked) <= 365 == verdicts.FORECAST_HISTORY_DAYS
    assert f["usage"]["used"] == 1

    async def down(sym, days):
        raise RuntimeError("Client error '401 Unauthorized'")
    monkeypatch.setattr(market, "history", down)
    r = client.post("/api/verdicts/forecast", json={"symbol": "SOL", "horizon_days": 7})
    assert r.status_code == 503 and "try again" in r.json()["detail"]["msg"].lower()
    monkeypatch.setattr(market, "history", spy)
    assert client.post("/api/verdicts/forecast", json={"symbol": "BTC", "horizon_days": 7}).json()["usage"]["used"] == 2


def test_debates_are_shared_per_coin_and_checks_per_text(monkeypatch):
    """Day 3 stress test (6 Dec): slide 32 has every member run a Debate at once, each a fresh strong-model call.
    Members asking about the same coin share one call; the same pasted forward shares one "Real or hype?" call."""
    import asyncio
    import time as _t
    import llm
    from features import news, verdicts
    calls = {"debate": 0, "check": 0}

    async def slow_debate(sym):
        calls["debate"] += 1
        await asyncio.sleep(0.05)
        return {"symbol": sym, "made_by": "ai", "bull": [], "bear": [], "chair": {}}
    monkeypatch.setattr(verdicts, "debate_for", slow_debate)

    async def fake_llm(**kw):
        calls["check"] += 1
        await asyncio.sleep(0.05)
        return {"verdict": "hype", "reasons": ["No named source"], "summary": "Hype."}
    monkeypatch.setattr(llm, "complete_json", fake_llm)

    async def go():
        a = await asyncio.gather(*(verdicts.shared_debate("ETH") for _ in range(50)))
        assert calls["debate"] == 1 and all(x is a[0] for x in a)
        await verdicts.shared_debate("SOL")
        assert calls["debate"] == 2
        await verdicts.shared_debate("ETH")                                  # later: still the shared one
        assert calls["debate"] == 2
        verdicts._debates["ETH"] = (_t.time() - verdicts.DEBATE_TTL_S - 1, verdicts._debates["ETH"][1])
        await verdicts.shared_debate("ETH")                                  # 2 hours on: a fresh debate
        assert calls["debate"] == 3
        texts = ["Govt to BAN bitcoin  next month!", "govt to ban bitcoin next month!"] * 20
        out = await asyncio.gather(*(news.shared_check(t) for t in texts))
        assert calls["check"] == 1 and all(o["verdict"] == "hype" for o in out)
        await news.shared_check("Some other forward")
        assert calls["check"] == 2
    asyncio.run(go())


def test_rules_debate_is_kept_only_briefly_and_a_failed_debate_is_not_charged(client, monkeypatch):
    import market
    import time as _t
    from features import verdicts
    qa_login(client, plan="lite")
    d = client.post("/api/verdicts/debate", json={"symbol": "ETH"}).json()
    assert d["made_by"] == "rules" and d["usage"]["used"] == 1                # QA mode: the rules debate
    verdicts._debates["ETH"] = (_t.time() - verdicts.DEBATE_RULES_TTL_S - 1, verdicts._debates["ETH"][1])

    async def down(sym, days):
        raise RuntimeError("coingecko answered 429")
    monkeypatch.setattr(market, "history", down)
    r = client.post("/api/verdicts/debate", json={"symbol": "ETH"})          # 5 min on, the rules one is not reused
    assert r.status_code == 503 and "try again" in r.json()["detail"]["msg"].lower()
    r = client.post("/api/verdicts/debate", json={"symbol": "XRP"})
    assert r.status_code == 503
    monkeypatch.undo()
    assert client.post("/api/verdicts/debate", json={"symbol": "BNB"}).json()["usage"]["used"] == 2   # failures refunded
