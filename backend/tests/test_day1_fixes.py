"""Day 1 browser test (4 Dec): What If without years of CoinGecko history, a visitor's free check on a busy error,
an unidentified token shown as "Looks safe", and the QA seed stopping startup."""
from conftest import run

from fastapi import HTTPException

PEPE = "0x6982508145454Ce325dDbE47a25d4ec3d2311933"


def _months(n, start_year=2021):
    return [(f"{start_year + i // 12}-{i % 12 + 1:02d}", 100.0 + i) for i in range(n)]


# ------------------------------------------------------------------------------------------ What If history ----
def test_monthly_closes_fall_back_to_exchange_candles_when_history_fails(monkeypatch):
    import market

    async def history(symbol, days):
        raise RuntimeError("401 Unauthorized: free key serves 365 days")

    async def exchange_monthly(symbol, months):
        return _months(months)
    monkeypatch.setattr(market, "history", history)
    monkeypatch.setattr(market, "exchange_monthly", exchange_monthly)
    rows = run(market.monthly_closes("BTC", 5))
    assert len(rows) == 61 and rows[0][0] == "2021-01"


def test_monthly_closes_prefer_full_daily_history(monkeypatch):
    import market

    async def history(symbol, days):
        return [(f"{ym}-28", px) for ym, px in _months(37, 2023)]

    async def exchange_monthly(symbol, months):
        raise AssertionError("exchange candles fetched although the history was complete")
    monkeypatch.setattr(market, "history", history)
    monkeypatch.setattr(market, "exchange_monthly", exchange_monthly)
    assert len(run(market.monthly_closes("ETH", 3))) == 37


def test_monthly_closes_keep_a_longer_short_history_over_fewer_candles(monkeypatch):
    import market

    async def history(symbol, days):
        return [(f"{ym}-28", px) for ym, px in _months(20)]

    async def exchange_monthly(symbol, months):
        return []
    monkeypatch.setattr(market, "history", history)
    monkeypatch.setattr(market, "exchange_monthly", exchange_monthly)
    assert len(run(market.monthly_closes("SOL", 5))) == 20


def test_whatif_works_when_coingecko_refuses_long_history(client, monkeypatch):
    import market

    async def history(symbol, days):
        raise RuntimeError("401 Unauthorized")

    async def exchange_monthly(symbol, months):
        return _months(months)
    monkeypatch.setattr(market, "history", history)
    monkeypatch.setattr(market, "exchange_monthly", exchange_monthly)
    r = client.post("/api/whatif", json={"monthly_inr": 1000, "coin": "BTC", "years": 3})
    assert r.status_code == 200, r.text
    assert r.json()["invested_inr"] == 36000


def test_whatif_says_history_is_unavailable_instead_of_500(client, monkeypatch):
    import market

    async def history(symbol, days):
        raise RuntimeError("401 Unauthorized")

    async def exchange_monthly(symbol, months):
        return []
    monkeypatch.setattr(market, "history", history)
    monkeypatch.setattr(market, "exchange_monthly", exchange_monthly)
    r = client.post("/api/whatif", json={"monthly_inr": 1000, "coin": "BTC", "years": 5})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "no_data"


# ------------------------------------------------------------------------- free check on a busy error ----
def test_visitor_keeps_free_check_when_coin_data_is_busy(client, monkeypatch):
    from features import xray
    busy = {"on": True}
    real = xray.cached_xray

    async def flaky(query):
        if busy["on"]:
            raise HTTPException(status_code=503, detail={"code": "data_unavailable", "msg": "Coin data isn't reachable"})
        return await real(query)
    monkeypatch.setattr(xray, "cached_xray", flaky)
    assert client.post("/api/xray", json={"query": "Bitcoin"}).status_code == 503
    busy["on"] = False
    r = client.post("/api/xray", json={"query": "Bitcoin"})
    assert r.status_code == 200, r.text                     # "Try again" works: the free check wasn't used up
    assert client.post("/api/xray", json={"query": "Ethereum"}).status_code == 402


def test_busy_errors_do_not_use_up_the_networks_visitor_allowance(client, mdb, monkeypatch):
    from features import xray

    async def busy(query):
        raise HTTPException(status_code=503, detail={"code": "data_unavailable", "msg": "busy"})
    monkeypatch.setattr(xray, "cached_xray", busy)
    for i in range(5):
        client.cookies.set("cz_anon", f"visitor{i}")
        assert client.post("/api/xray", json={"query": "Bitcoin"}).status_code == 503
    rows = run(_counts(mdb))
    assert rows and all(n == 0 for n in rows.values()), rows


async def _counts(mdb):
    return {d["_id"]: d.get("n", 0) async for d in mdb.anon_usage.find({})}


# ------------------------------------------------------------------- unidentified token never "safe" ----
def test_unranked_token_with_a_clean_scan_is_not_safe():
    from features.xray import NOT_RANKED, score_of
    red = [{"title": NOT_RANKED, "severity": "high"}]
    green = ["You can sell it: no sell block found", "Spread out: the top 10 wallets hold 37%"]
    assert score_of(red, green)[1] == "risky"               # was 29, "safe"


def test_busy_price_sites_give_an_honest_flag_and_no_cached_answer(monkeypatch):
    import market
    from features import xray
    calls = {"n": 0}

    async def search(q):
        calls["n"] += 1
        raise RuntimeError("coingecko is cooling down")

    async def scan(chain, contract, unlisted=False, listed_on=None):
        return [], ["You can sell it: no sell block found", "Spread out: the top 10 wallets hold 37%"], {"holders": 500}

    async def no_treasury(cid):
        return None
    monkeypatch.setattr(market, "search", search)
    monkeypatch.setattr(xray, "goplus_scan", scan)
    monkeypatch.setattr(market, "public_treasury", no_treasury)
    out = run(xray.cached_xray(PEPE))
    titles = [f["title"] for f in out["red_flags"]]
    assert xray.LOOKUP_FAILED in titles and xray.NOT_RANKED not in titles
    assert out["label"] == "risky" and out["partial"] is True
    run(xray.cached_xray(PEPE))
    assert calls["n"] == 2                                  # the half-checked answer wasn't cached for 10 minutes


def test_a_full_answer_is_still_cached(monkeypatch):
    import market
    from features import xray
    calls = {"n": 0}
    real = xray.run_xray

    async def counted(q):
        calls["n"] += 1
        return await real(q)
    monkeypatch.setattr(xray, "run_xray", counted)
    run(xray.cached_xray("blnance.com"))
    run(xray.cached_xray("blnance.com"))
    assert calls["n"] == 1
    market.clear_cache()


# ------------------------------------------------------------------------------------------ QA seed ----
def test_seed_skips_a_failing_market_step_instead_of_stopping_startup(mdb, monkeypatch):
    from features import verdicts

    async def rate_limited(ctx):
        raise RuntimeError("coingecko answered 429")
    monkeypatch.setattr(verdicts, "job_daily", rate_limited)
    import seed
    import state
    state.set_db(mdb)                                             # the content editors save through the app's db
    out = run(seed.seed_demo(mdb))
    assert out["verdicts"].startswith("skipped")
    assert run(mdb.airdrops.count_documents({})) > 0      # the rest of the sample content still loaded


# ---- Day 1 + Day 2 QA, 4 Dec ----
def test_hinglish_buy_questions_find_the_coin(monkeypatch):
    import asyncio

    from features import xray
    for q, coin in [("dogecoin kharidu?", "dogecoin"), ("bitcoin kharidna chahiye?", "bitcoin"),
                    ("solana mein paisa lagau kya", "solana")]:
        words = [w for w in q.replace("?", "").split() if w.lower() not in xray.QUESTION_WORDS]
        assert words == [coin], (q, words)


def test_price_sites_are_not_unknown_sites():
    from features import xray
    for url in ("https://dexscreener.com/solana/7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr", "https://pump.fun/coin/abc",
                "birdeye.so/token/xyz"):
        red, green = xray.link_flags(url)
        assert not any(f["title"] == xray.UNKNOWN_SITE for f in red), url
        assert not any("Official domain" in g for g in green), url
    red, _ = xray.link_flags("https://dexscreener-airdrop-claim.com/x")
    assert red, "a copy of a data site with bait words still gets flagged"


def test_token_page_link_in_a_tip_is_the_tips_token():
    from features import xray
    mint = "9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump"
    assert xray.token_in_message(f"100x pakka 🚀 https://pump.fun/coin/{mint} jaldi lo") == mint
    assert xray.token_in_message(f"check https://solscan.io/token/{mint}") == mint
    # a dexscreener pair address is not the token: left alone
    assert xray.token_in_message("50x https://dexscreener.com/solana/7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr") is None


def test_small_or_unlisted_coins_are_never_looks_safe():
    from features import xray
    small = [xray._flag("Small coin (under $50 million)", "x", "medium")]
    assert xray.score_of(small, ["Listed on Binance", "Ranked #90 by market size", "You can sell it"], rank=1321)[1] == "risky"
    unlisted = [xray._flag(xray.NOT_ON_EXCHANGES, "x", "medium")]
    assert xray.score_of(unlisted, ["Ranked #90 by market size", "a", "b"], rank=90)[1] == "risky"
    assert xray.score_of([], ["Top 1 coin by market size", "Listed on both Binance and KuCoin"], rank=1)[1] == "safe"
