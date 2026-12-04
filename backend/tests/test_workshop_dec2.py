"""Workshop readiness, 2 Dec 2026 (2X Alpha, 4–6 Dec): what the slides show members doing in Coinzeye live.

X-Ray's four checks and the pasted-tip scan, fewer CoinGecko calls, the workshop pass, airdrop cost.
"""
from datetime import timedelta

import pytest

from conftest import login, qa_login, run


# ---------------------------------------------------------------- X-Ray: the four checks ----
def test_coin_xray_has_the_four_checks(client):
    qa_login(client)
    r = client.post("/api/xray", json={"query": "Bitcoin"}).json()
    ch = r["checks"]
    assert ch["what_it_does"]
    assert ch["supply"]["capped"] is True and "21 million" in ch["supply"]["line"]
    assert ch["holders"]["kind"] == "companies" and "Strategy" in ch["holders"]["line"]
    assert ch["chart"]["trend"] in ("up", "down", "sideways") and "90-day low" in ch["chart"]["line"]


def test_uncapped_coin_says_more_can_be_made(client):
    qa_login(client)
    ch = client.post("/api/xray", json={"query": "ETH"}).json()["checks"]
    assert ch["supply"]["capped"] is False and "more can be created" in ch["supply"]["line"]


def test_usd_never_prints_scientific_notation():
    from features.xray import _usd
    assert _usd(86620.0) == "$86,620"
    assert _usd(1.5712) == "$1.57"
    assert "e-" not in _usd(0.00000203) and _usd(0.00000203).startswith("$0.00000")


# ---------------------------------------------------------------- X-Ray: a pasted tip ----
CONTRACT = "0x" + "ab" * 20


def test_pasted_tip_scans_the_contract_inside_it(client):
    qa_login(client)
    msg = f"New gem on BSC, buy now before listing! Contract {CONTRACT} 100x guaranteed"
    r = client.post("/api/xray", json={"query": msg}).json()
    assert r["kind"] == "message"
    assert r["coin"] and r["coin"]["contract"] == CONTRACT
    sec = r["coin"]["security"]
    assert set(sec) >= {"creator", "holders", "top10_pct", "can_sell"}       # who made it / holds it / can you sell
    assert any(f.get("about") == "token" for f in r["red_flags"])
    assert "Promises guaranteed returns" in {f["title"] for f in r["red_flags"]}


def test_message_about_bitcoin_is_judged_on_the_message():
    """Naming a top-10 coin must not cap a scam message at 'Looks safe'."""
    from features.xray import run_xray
    r = run(run_xray("Send 0.1 BTC to this wallet address and we double it in 24 hours, guaranteed. $BTC"))
    assert r["label"] == "likely_scam"


@pytest.mark.parametrize("text,title", [
    ("Bhai $BONK abhi le lo, 10x pakka", "Promises guaranteed returns"),
    ("Paisa double in 7 days, loss nahi hoga", "Promises to multiply your money"),
    ("sirf aaj ke liye offer, jaldi karo", "Rushes you"),
    ("Admin ne bola hai pump aa raha hai", "Claims inside information"),
])
def test_hinglish_tips_are_caught(text, title):
    from features.xray import message_flags
    assert title in {f["title"] for f in message_flags(text)[0]}


@pytest.mark.parametrize("text", ["Deepak sir said meme coins can do 10x to 20x, keep it to 5%",
                                  "Pakistan match tonight, are you coming to the call?"])
def test_normal_messages_stay_clean(text):
    from features.xray import message_flags
    assert message_flags(text)[0] == []


def test_token_in_message():
    from features.xray import token_in_message
    assert token_in_message(f"buy {CONTRACT} now") == CONTRACT
    assert token_in_message("Bhai $bonk le lo") == "BONK"
    assert token_in_message("pay $100 to join") is None
    assert token_in_message("see https://example.com/abcdefghijkmnopqrstuvwxyz123456789") is None


# ---------------------------------------------------------------- token security scan ----
def test_burned_and_locked_tokens_are_not_top_holders():
    """CAKE: 94% sits in the burn address. It can't be sold, so it isn't 'a few wallets that can dump'."""
    from features.xray import read_goplus
    d = {"is_honeypot": "0", "is_open_source": "1", "holder_count": "1906869", "creator_percent": "0",
         "holders": [{"address": "0x000000000000000000000000000000000000dead", "percent": "0.944", "is_locked": 1},
                     {"address": "0xf977814e90da44bfa03b6295a0616a897441acec", "percent": "0.010", "is_locked": 0},
                     {"address": "0x1111111111111111111111111111111111111111", "percent": "0.30", "is_locked": 1}]}
    red, green, facts = read_goplus(d)
    assert facts["top10_pct"] == 1.0 and facts["can_sell"] is True
    assert not any("Top 10" in f["title"] for f in red)


def test_honeypot_and_solana_freeze_mean_you_cannot_sell():
    from features.xray import read_goplus
    assert read_goplus({"is_honeypot": "1"})[2]["can_sell"] is False
    red, _, facts = read_goplus({"freezable": {"status": "1"}, "mintable": {"status": "0"}})
    assert facts["can_sell"] is False and "Creator can freeze your tokens" in {f["title"] for f in red}


def test_creator_holding_a_big_pile_is_flagged():
    from features.xray import read_goplus
    red, _, facts = read_goplus({"is_honeypot": "0", "creator_percent": "0.25", "creator_address": "0x" + "1" * 40})
    assert facts["creator_pct"] == 25.0 and facts["creator"].startswith("0x1111")
    assert any(f["title"].startswith("Creator still holds") for f in red)


# ---------------------------------------------------------------- fewer CoinGecko calls ----
class StubMarket:
    """A live-like provider that counts calls."""
    def __init__(self, fail_detail=False):
        self.calls = {"top": 0, "detail": 0, "search": 0}
        self.fail_detail = fail_detail

    async def top_coins(self, n):
        self.calls["top"] += 1
        return [{"id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "rank": 1, "price_usd": 60000.0,
                 "market_cap_usd": 1.2e12, "volume_24h_usd": 3e10, "change_24h": -1.0, "ath_usd": 126080.0,
                 "circulating_supply": 20.1e6, "total_supply": 20.1e6, "max_supply": 21e6},
                {"id": "ripple", "symbol": "XRP", "name": "XRP", "rank": 6, "price_usd": 1.2,
                 "market_cap_usd": 7e10, "volume_24h_usd": 2e9, "change_24h": 2.0, "ath_usd": 3.6,
                 "circulating_supply": 63e9, "total_supply": 99e9, "max_supply": 100e9},
                {"id": "kucoin-shares", "symbol": "KCS", "name": "KuCoin", "rank": 74, "price_usd": 6.5,
                 "market_cap_usd": 9e8, "volume_24h_usd": 1e6, "change_24h": 0.0, "ath_usd": 28.0,
                 "circulating_supply": 140e6, "total_supply": 140e6, "max_supply": None}]

    async def detail(self, cid):
        self.calls["detail"] += 1
        if self.fail_detail:
            raise RuntimeError("429")
        return {"id": cid, "symbol": cid[:3].upper(), "name": cid.title(), "rank": 99, "price_usd": 1.0,
                "description": f"{cid} description", "genesis_date": "2009-01-03", "chain": None, "contract": None,
                "categories": [], "homepage": None}

    async def search_id(self, q):
        self.calls["search"] += 1
        return {"brett": "based-brett"}.get(q.lower())

    async def search(self, q):
        raise AssertionError("contract path not used here")


def _use(monkeypatch, stub):
    import market
    monkeypatch.setattr(market, "provider", lambda: stub)


@pytest.mark.parametrize("q,cid", [("eth", None), ("Bitcoin", "bitcoin"), ("btc", "bitcoin"), ("Ripple", "ripple"),
                                   ("xrp", "ripple"), ("kucoin", "kucoin-shares"), ("KCS", "kucoin-shares")])
def test_names_and_symbols_match_the_top_list(q, cid):
    import market
    rows = run(StubMarket().top_coins(250))
    hit = market.match_row(q, rows)
    assert (hit or {}).get("id") == cid


def test_top_coin_lookup_needs_no_search_and_shares_details(monkeypatch, mdb):
    import market
    import state
    state.set_db(mdb)
    stub = StubMarket()
    _use(monkeypatch, stub)
    c = run(market.search("Bitcoin"))
    assert c["price_usd"] == 60000.0 and c["rank"] == 1 and c["description"] == "bitcoin description"
    assert stub.calls == {"top": 1, "detail": 1, "search": 0}
    market.clear_cache()                       # another worker: Mongo already has the details
    run(market.search("BTC"))
    assert stub.calls["detail"] == 1


def test_rate_limited_detail_still_answers_from_the_top_list(monkeypatch, mdb):
    import market
    import state
    state.set_db(mdb)
    _use(monkeypatch, StubMarket(fail_detail=True))
    c = run(market.search("XRP"))
    assert c["name"] == "XRP" and c["max_supply"] == 100e9 and c["partial"] is True


def test_coin_outside_top_list_uses_search_once_across_workers(monkeypatch, mdb):
    import market
    import state
    state.set_db(mdb)
    stub = StubMarket()
    _use(monkeypatch, stub)
    run(market.search("BRETT"))
    market.clear_cache()
    run(market.search("brett"))
    assert stub.calls["search"] == 1


def test_top_list_falls_back_to_last_good_copy(monkeypatch, mdb):
    import market
    import state
    state.set_db(mdb)
    stub = StubMarket()
    _use(monkeypatch, stub)
    assert run(market.top_rows())
    market.clear_cache()

    async def boom(n):
        raise RuntimeError("cool-down")
    stub.top_coins = boom
    assert [r["id"] for r in run(market.top_rows())][:1] == ["bitcoin"]


def test_warm_up_job_fills_the_cache(mdb):
    import state
    from features import xray
    from jobs.registry import JOBS, Ctx
    from growth.clock import utcnow
    state.set_db(mdb)
    assert "xray_warm" in JOBS
    r = run(xray.job_warm(Ctx(mdb, utcnow(), manual=True)))
    assert r["warmed"] >= 5


# ---------------------------------------------------------------- workshop pass ----
def _ist_today():
    from growth.clock import IST, utcnow
    return utcnow().astimezone(IST).date()


def test_workshop_pass_opens_every_tool_for_a_free_account(client, mdb):
    login(client)
    run(mdb.users.update_many({}, {"$set": {"trial_ends_at": None}}))          # trial over: Free
    assert client.get("/api/auth/me").json()["plan"]["plan"] == "free"
    saved = dict(client.cookies)
    client.cookies.clear()
    qa_login(client, role="admin")
    until = (_ist_today() + timedelta(days=4)).isoformat()
    r = client.post("/api/admin/settings", json={"event_pass_until": until})
    assert r.status_code == 200 and r.json()["event_pass_until"] == until
    client.cookies.clear()
    for k, v in saved.items():
        client.cookies.set(k, v)
    p = client.get("/api/auth/me").json()["plan"]
    assert p["plan"] == "pro" and p["source"] == "event" and p["event_pass_until"]
    assert p["features"]["airdrops"] and p["features"]["ask"]


def test_workshop_pass_is_not_a_plan_for_bulk_alerts_or_reports(mdb):
    import appsettings
    import plans
    run(mdb.users.insert_one({"_id": "u1", "phone": "+919000000001"}))
    run(mdb.settings.replace_one({"_id": "app"}, {"_id": "app", "event_pass_until": _ist_today().isoformat()}, upsert=True))
    appsettings.reset_cache()
    assert run(plans.effective_plan(mdb, {"_id": "u1"}))["source"] == "event"
    assert "u1" not in run(plans.nonfree_plans(mdb))


def test_workshop_pass_ends_after_its_day(mdb):
    import appsettings
    import plans
    from growth.clock import utcnow
    run(mdb.settings.replace_one({"_id": "app"}, {"_id": "app", "event_pass_until": _ist_today().isoformat()}, upsert=True))
    appsettings.reset_cache()
    later = utcnow() + timedelta(days=2)
    assert run(plans.effective_plan(mdb, {"_id": "u2"}, now=later))["plan"] == "free"


def test_paid_member_keeps_their_own_plan_during_the_pass(mdb):
    import appsettings
    import plans
    from growth.clock import utcnow
    run(mdb.subscriptions.insert_one({"user_id": "u3", "status": "active", "plan": "lite",
                                      "current_end": utcnow() + timedelta(days=20)}))
    run(mdb.settings.replace_one({"_id": "app"}, {"_id": "app", "event_pass_until": _ist_today().isoformat()}, upsert=True))
    appsettings.reset_cache()
    ep = run(plans.effective_plan(mdb, {"_id": "u3"}))
    assert ep["plan"] == "pro" and ep["paid_until"]          # features open; their subscription is still shown


@pytest.mark.parametrize("value,ok", [("", True), (None, True), ("2020-01-01", False), ("not a date", False),
                                      ("far", False)])
def test_workshop_pass_validation(value, ok):
    import appsettings
    if value == "far":
        value = (_ist_today() + timedelta(days=appsettings.EVENT_PASS_MAX_DAYS + 1)).isoformat()
    if ok:
        assert appsettings.validate({"event_pass_until": value}) == {"event_pass_until": None}
    else:
        with pytest.raises(appsettings.SettingsError):
            appsettings.validate({"event_pass_until": value})


# ---------------------------------------------------------------- airdrop cost ----
def test_airdrop_cost_is_saved_and_shown(client):
    qa_login(client, role="admin")
    body = {"name": "Demo Drop", "status": "live", "cost": "Only network fees, about $1",
            "deadline": (_ist_today() + timedelta(days=10)).isoformat(), "steps": [{"text": "Swap once."}]}
    r = client.post("/api/admin/airdrops", json=body)
    assert r.status_code in (200, 201), r.text
    items = client.get("/api/airdrops").json()
    rows = items.get("items", items) if isinstance(items, dict) else items
    assert any(a.get("cost") == "Only network fees, about $1" for a in rows)


# ---------------------------------------------------------------- game tokens (3 Dec) ----
# GoPlus's real answer for The Sandbox (SAND, Ethereum) on 3 Dec: honeypot + owner can change balances, because the
# game's contract lets an operator move tokens. 205k holders, on Binance and Coinbase. X-Ray said "likely scam 97".
SAND_GOPLUS = {"is_honeypot": "1", "cannot_sell_all": "0", "owner_change_balance": "1", "hidden_owner": "1",
               "is_mintable": "0", "is_open_source": "1", "holder_count": "205732", "creator_percent": "0.000000",
               "is_in_cex": {"listed": "1", "cex_list": ["Binance", "Coinbase"]},
               "holders": [{"address": "0xca97e500d1720ee788856fb20fa6a6063648c00c", "percent": "0.371", "is_locked": 0},
                           {"address": "0x50260de69a417e8e5400ac186c19d7d69be8f705", "percent": "0.064", "is_locked": 0},
                           {"address": "0xf977814e90da44bfa03b6295a0616a897441acec", "percent": "0.064", "is_locked": 0},
                           {"address": "0x40ec5b33f54e0e8a33a975908c5ba1c14e5bbbdf", "percent": "0.040", "is_locked": 0},
                           {"address": "0x8ffa64fb50559c3ff09a1022b84b2c5233ed8068", "percent": "0.021", "is_locked": 0},
                           {"address": "0x5a52e96bacdabb82fd05763e25335261b270efcb", "percent": "0.017", "is_locked": 0},
                           {"address": "0x76ec5a0d3632b2133d9f1980903305b62678fbd3", "percent": "0.012", "is_locked": 0},
                           {"address": "0x690c3eebf6ee237f00fc96f9766282f096c191cc", "percent": "0.011", "is_locked": 0},
                           {"address": "0x611f7bf868a6212f871e89f7e44684045ddfb09d", "percent": "0.010", "is_locked": 0},
                           {"address": "0x37a23c5916379647d6597a0bd81cbf951f51c79b", "percent": "0.010", "is_locked": 0}]}


def test_game_token_on_big_exchanges_is_not_called_a_honeypot():
    from features.xray import read_goplus, score_of
    red, green, facts = read_goplus(SAND_GOPLUS, ["Binance", "KuCoin"])
    titles = {f["title"] for f in red}
    assert "Contract can block selling (honeypot)" not in titles and "Owner can change balances" not in titles
    assert "The team controls the token's code" in titles
    assert facts["can_sell"] is True and facts["traded_on"] == ["Binance", "KuCoin", "Coinbase"]
    assert {f["title"] for f in red if f["severity"] == "high"} == {"Top 10 wallets hold 62%"}, red
    green = ["Listed on both Binance and KuCoin"] + green
    assert score_of(red, green, 241, established=True)[1] == "risky"          # risky, not scam and not safe


def test_goplus_exchange_list_alone_counts_for_the_contract():
    """Price sites busy (no listings passed): GoPlus's own exchange list for this contract is enough."""
    from features.xray import read_goplus
    red, _, facts = read_goplus(SAND_GOPLUS)
    assert facts["can_sell"] is True and facts["traded_on"] == ["Binance", "Coinbase"]
    assert not any(f["severity"] == "high" for f in red if not f["title"].startswith("Top 10"))


def test_unlisted_honeypot_is_still_a_honeypot():
    """A token on no big exchange keeps the full warnings: this is the WhatsApp-tip case the scan is for."""
    from features.xray import read_goplus, score_of
    d = {**SAND_GOPLUS, "is_in_cex": {"listed": "1", "cex_list": ["SomeSmallDex"]}}
    red, green, facts = read_goplus(d)
    titles = {f["title"] for f in red}
    assert {"Contract can block selling (honeypot)", "Owner can change balances"} <= titles
    assert facts["can_sell"] is False and facts["traded_on"] == []
    assert any(f["title"].startswith("Top 10") and f["severity"] == "high" for f in red)
    assert score_of(red, green)[1] == "likely_scam"


def test_established_coin_is_risky_at_worst_but_messages_are_not_capped():
    from features.xray import score_of
    bad = [{"title": t, "severity": "high"} for t in ("Down 45% in a day", "Top 10 wallets hold 90%", "x")]
    assert score_of(bad, [], 300)[1] == "likely_scam"
    assert score_of(bad, [], 300, established=True)[1] == "risky"
    lookalike = bad + [{"title": "Fake site", "severity": "high", "decisive": True}]
    assert score_of(lookalike, [], 300, established=True)[1] == "likely_scam"


def test_coin_flags_marks_ranked_listed_coin_established(monkeypatch):
    import market
    from features import xray

    async def search(q):
        return {"symbol": "SAND", "name": "The Sandbox", "rank": 241, "market_cap_usd": 3e8, "volume_24h_usd": 3e7,
                "change_24h": -2.0, "chain": "ethereum", "contract": "0x3845badade8e6dff049820680d1f14bd3903a5d0",
                "categories": ["Gaming (GameFi)"]}

    async def listings(ex):
        return {"SAND", "BTC"}

    async def scan(chain, contract, unlisted=False, listed_on=None):
        return xray.read_goplus(SAND_GOPLUS, listed_on)

    monkeypatch.setattr(market, "search", search)
    monkeypatch.setattr(market, "listings", listings)
    monkeypatch.setattr(xray, "goplus_scan", scan)
    import asyncio
    red, green, c = asyncio.run(xray.coin_flags("SAND"))
    assert c["established"] is True
    assert xray.score_of(red, green, c["rank"], c["established"])[1] == "risky"

    async def search_unranked(q):
        return {**(await search(q)), "rank": None}
    monkeypatch.setattr(market, "search", search_unranked)
    red, green, c = asyncio.run(xray.coin_flags("SAND"))
    assert c["established"] is False                     # a copycat "SAND" with no rank gets no benefit of the doubt


# ---------------------------------------------------------------- Day 1 deck test (3 Dec) ----
def test_supply_numbers_round_up_to_the_next_word():
    from features.xray import _count
    assert _count(999_600_000) == "1 billion" and _count(998_000_000) == "998 million"
    assert _count(21_000_000) == "21 million" and _count(88e12) == "88 trillion"


def test_top_ten_coin_with_admin_controls_still_looks_safe():
    """USDT (rank 3) has a freeze/mint admin, like every big stablecoin; it's the coin members buy on P2P."""
    from features.xray import TEAM_CONTROLS, score_of
    red = [{"title": TEAM_CONTROLS, "severity": "medium"}, {"title": "Creator can mint more tokens", "severity": "medium"}]
    assert score_of(red, ["Top 3 coin by market size", "Listed on both Binance and KuCoin"], 3, True)[1] == "safe"
    assert score_of(red, ["Listed on both Binance and KuCoin"], 241, True)[1] == "risky"


ROWS = [{"id": "bitcoin", "symbol": "btc", "name": "Bitcoin"}, {"id": "ethereum", "symbol": "eth", "name": "Ethereum"},
        {"id": "solana", "symbol": "sol", "name": "Solana"}, {"id": "binancecoin", "symbol": "bnb", "name": "BNB"},
        {"id": "polygon-ecosystem-token", "symbol": "pol", "name": "POL (ex-MATIC)"}]


def test_misspelt_big_coins_are_found():
    from market import fuzzy_row
    assert fuzzy_row("etherium", ROWS)["id"] == "ethereum"
    assert fuzzy_row("Solona", ROWS)["id"] == "solana"
    assert fuzzy_row("bitcon", ROWS)["id"] == "bitcoin"
    assert fuzzy_row("bitcone", ROWS) is None          # two letters off a 7-letter name: a different coin
    assert fuzzy_row("sol", ROWS) is None and fuzzy_row("pepe", ROWS) is None   # short names and tickers: exact only
    assert fuzzy_row("0x1234", ROWS) is None


def test_deck_names_map_to_the_right_coin(monkeypatch):
    """'Binance coin' → BNB (not 币安人生), 'Polygon'/'MATIC' → POL, 'A16Z' → ElizaOS (ex-ai16z), no /search call."""
    import asyncio

    import market

    class P:
        async def top_coins(self, n):
            return ROWS

        async def detail(self, cid):
            return {"id": cid, "symbol": cid[:3].upper(), "name": cid}

        async def search_id(self, q):
            raise AssertionError(f"/search called for {q}")
    monkeypatch.setattr(market, "provider", lambda: P())
    market._cache.clear() if hasattr(market, "_cache") else None
    from features.xray import coin_query
    for q, want in [("Binance coin", "binancecoin"), ("Polygon", "polygon-ecosystem-token"),
                    ("MATIC", "polygon-ecosystem-token"), ("A16Z", "elizaos"), ("etherium", "ethereum")]:
        got = asyncio.run(market._search(coin_query(q)))
        assert got and got["id"] == want, (q, got)


def test_ask_ignores_uploaded_notes(monkeypatch):
    """An answer cached before the notes were uploaded is not served after (Day 1 test, 3 Dec)."""
    import asyncio

    from mongomock_motor import AsyncMongoMockClient

    import state
    from features import ask
    d = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(ask, "db", lambda: d)
    ask.reset_kb_cache()
    q = "What is staking for this test?"
    asyncio.run(ask.ingest(d, "Day 2 notes", "Staking means locking a coin on KuCoin Earn to get a yearly rate. " * 20))
    ask.reset_kb_cache()
    out = asyncio.run(ask.answer(q, []))
    # 4 Dec: Ask answers from Claude's own knowledge; uploaded notes are not searched or shown as sources.
    assert out["answer"] and out["sources"] == [], out


def test_ask_follow_up_sends_the_previous_chat(monkeypatch):
    import asyncio

    from features import ask
    seen = {}

    async def fake_complete(**kw):
        seen.update(kw)
        return {"answer": "More on staking.", "refused": False}
    monkeypatch.setattr(ask.llm, "complete_json", fake_complete)
    hist = [{"role": "user", "text": "What is staking?"}, {"role": "assistant", "text": "Staking is ..."}]
    out = asyncio.run(ask.answer("Tell me more", hist))
    assert out["answer"] == "More on staking." and out["sources"] == []
    assert "What is staking?" in seen["prompt"] and "Session notes" not in seen["prompt"]
    assert "own knowledge" in seen["system"]


def test_short_questions_about_one_coin_find_the_coin(monkeypatch):
    import asyncio

    import market
    from features.xray import coin_in_question

    async def rows():
        return ROWS + [{"id": "ripple", "symbol": "xrp", "name": "XRP"}]
    monkeypatch.setattr(market, "top_rows", rows)
    ask = lambda q: asyncio.run(coin_in_question(q))   # noqa: E731
    assert ask("Is Bitcoin safe?") == "Bitcoin"
    assert ask("Should I buy Solana now") == "Solana"
    assert ask("XRP kaisa hai") == "XRP"
    assert ask("bitcoin le lu kya") == "bitcoin"
    assert ask("Is etherium a scam?") == "etherium"          # near spelling, found later by fuzzy_row
    assert ask("What about $BTC") == "BTC"
    assert ask("Bitcoin") is None                            # a plain name needs no help
    assert ask("ETH or SOL") is None                         # two coins: left as it is
    assert ask("Is ZorbaCoin safe?") is None                 # not a coin people know: the normal search runs
    assert ask("Join my group to earn daily, send USDT now please bhai") is None


def test_scammy_message_naming_a_coin_is_still_a_message(monkeypatch):
    import asyncio

    import market
    from features import xray

    async def rows():
        return ROWS
    monkeypatch.setattr(market, "top_rows", rows)

    async def flags(q):
        return [], ["Top 1 coin by market size"], {"name": "Bitcoin", "symbol": "BTC", "rank": 1}
    monkeypatch.setattr(xray, "coin_flags", flags)
    monkeypatch.setattr(xray, "latest_verdict", None, raising=False)
    out = asyncio.run(xray.run_xray("Bitcoin double pakka, send 1000 USDT now"))
    assert out["kind"] == "message" and out["label"] != "safe"


def test_chat_spellings_reach_the_right_coin(monkeypatch):
    import asyncio

    import market
    from features.xray import coin_query
    assert coin_query("Bitcoin?") == "Bitcoin" and coin_query("$PEPE!") == "PEPE" and coin_query("Shiba Inu token") == "Shiba Inu"

    class P:
        async def top_coins(self, n):
            return ROWS

        async def detail(self, cid):
            return {"id": cid, "symbol": cid[:3].upper(), "name": cid}

        async def search_id(self, q):
            raise AssertionError(f"/search called for {q}")
    monkeypatch.setattr(market, "provider", lambda: P())
    for q, want in [("Floki Inu", "floki"), ("Ripple XRP", "ripple"), ("बिटकॉइन", "bitcoin"), ("Bitcoin?", "bitcoin")]:
        got = asyncio.run(market._search(coin_query(q)))
        assert got and got["id"] == want, (q, got)
