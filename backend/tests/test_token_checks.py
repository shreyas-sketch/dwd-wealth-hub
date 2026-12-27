"""Deeper X-Ray checks: test sell, owner powers, trading pool, and honest answers when a source doesn't reply."""
import json
import re

import httpx
import pytest
from conftest import run

from features import token_checks as tc
from features import xray

TOKEN = "0x" + "ab" * 20
OTHER = "0x" + "cd" * 20
DAY = 86400
_REAL_CLIENT = httpx.AsyncClient


def _apply(red=None, green=None, ranked=False, has_age=False, **facts):
    red, green = red or [], green or []
    tc.apply(red, green, facts, ranked=ranked, has_age=has_age)
    return {f["title"]: f for f in red}, green, facts


# ------------------------------------------------------------------ reading the sources ----
def test_pools_count_only_this_token_on_one_chain():
    now = 1_800_000_000
    pair = lambda chain, base, usd, b, s, days: {               # noqa: E731
        "chainId": chain, "baseToken": {"address": base}, "liquidity": {"usd": usd} if usd is not None else None,
        "txns": {"h24": {"buys": b, "sells": s}}, "pairCreatedAt": (now - days * DAY) * 1000}
    d = {"pairs": [pair("ethereum", TOKEN.upper().replace("0X", "0x"), 9000, 5, 4, 40), pair("ethereum", TOKEN, 1000, 1, 1, 3),
                   pair("ethereum", OTHER, 10**9, 999, 999, 900), pair("pulsechain", TOKEN, 10**8, 50, 50, 800)]}
    want = {"chain_id": "1", "liquidity_usd": 10000, "buys_24h": 6, "sells_24h": 5, "pool_age_days": 40}
    assert tc.read_pools(d, TOKEN, "1", now) == want and tc.read_pools(d, TOKEN, None, now) == want
    assert tc.read_pools(d, TOKEN, "56", now) == {} and tc.read_pools(None, TOKEN) == {}
    # a launchpad pool reports no money figure: unknown, not "$0"
    assert tc.read_pools({"pairs": [pair("bsc", TOKEN, None, 9, 9, 0)]}, TOKEN, None, now)["liquidity_usd"] is None


def test_sell_test_reads_pass_fail_and_no_answer():
    ok = {"simulationSuccess": True, "honeypotResult": {"isHoneypot": False}, "simulationResult": {"buyTax": 2, "sellTax": 2.19}}
    assert tc.read_sell_test(ok) == {"sell_test": "passed", "buy_tax_pct": 2.0, "sell_tax_pct": 2.19}
    assert tc.read_sell_test({**ok, "honeypotResult": {"isHoneypot": True}})["sell_test"] == "failed"
    failed = tc.read_sell_test({"simulationSuccess": False, "holderAnalysis": {"holders": "1896", "failed": "549"}})
    assert "sell_test" not in failed and failed["wallets_failed"] == 549
    assert tc.read_sell_test(None) == {}


def test_owner_powers_only_count_while_someone_owns_it():
    powers = {"is_open_source": "1", "transfer_pausable": "1", "is_blacklisted": "1", "is_proxy": "0", "hidden_owner": "0"}
    gone = tc.owner_facts({**powers, "owner_address": "0x" + "0" * 40}, TOKEN)                  # PEPE
    assert gone["owner"] == "none" and gone["owner_powers"] == []
    live = tc.owner_facts({**powers, "owner_address": OTHER}, TOKEN)
    assert live["owner"] == "active" and live["owner_powers"] == ["pause trading", "block wallets"]
    assert tc.owner_facts({**powers, "owner_address": "0x" + "0" * 40, "can_take_back_ownership": "1"}, TOKEN)["owner"] == "hidden"
    assert tc.owner_facts({"owner_address": "", "is_open_source": "1"}, TOKEN)["owner"] is None    # not known, not "none"
    assert tc.owner_facts({"is_open_source": "1", "hidden_owner": "0"}, TOKEN)["owner"] == "none"  # LINK: no owner at all
    assert tc.owner_facts({"is_proxy": "1", "is_blacklisted": "1"}, TOKEN)["owner"] is None
    sol = tc.owner_facts({"mintable": {"status": "1"}, "freezable": {"status": "0"}}, "So1")
    assert sol == {"owner": "active", "owner_powers": ["print more tokens"]}


def test_burned_locked_and_self_held_pool_shares_are_locked():
    lp = [{"address": TOKEN.upper().replace("0X", "0x"), "percent": "0.5"}, {"address": "0x" + "0" * 40, "percent": "0.2"},
          {"address": OTHER, "percent": "0.1", "is_locked": 1}, {"address": OTHER, "percent": "0.2", "is_locked": 0}]
    assert tc.owner_facts({"lp_holders": lp}, TOKEN)["pool_locked_pct"] == 80
    assert "pool_locked_pct" not in tc.owner_facts({"lp_holders": []}, TOKEN)


# ------------------------------------------------------------------ rules ----
def test_failed_sell_is_a_warning_and_two_failures_are_a_scam():
    red, green, f = _apply(green=["You can sell it: no sell block found"], can_sell=True, sell_test="failed")
    assert tc.SELL_FAILED in red and green == [] and f["can_sell"] is False
    both = [{"title": tc.BLOCKED, "detail": "", "severity": "high"}]
    tc.apply(both, [], {"can_sell": False, "sell_test": "failed"}, ranked=False, has_age=True)
    assert both[0]["decisive"] and len(both) == 1 and xray.score_of(both, [])[1] == "likely_scam"


def test_a_passed_test_never_overrules_a_block_the_scan_found():
    _, _, f = _apply(red=[{"title": tc.BLOCKED, "detail": "", "severity": "high"}], can_sell=False, sell_test="passed")
    assert f["can_sell"] is False


def test_coin_on_a_big_exchange_gets_no_pool_or_owner_warnings():
    red, _, f = _apply(traded_on=["Binance"], can_sell=True, sell_test="failed", owner="hidden", owner_powers=["pause trading"],
                       wallets_tested=100, wallets_failed=90, liquidity_usd=10, buys_24h=900, sells_24h=0, pool_locked_pct=0,
                       pool_age_days=1)
    assert red == {} and f["can_sell"] is True and "pool_locked_pct" not in f


def test_risky_new_token_gets_the_pool_warnings():
    red, _, _ = _apply(liquidity_usd=4200, buys_24h=400, sells_24h=2, pool_locked_pct=0, pool_age_days=0, owner="active",
                       owner_powers=["pause trading", "block wallets"])
    assert set(red) == {"Almost no money in its trading pool ($4K)", "Almost nobody has sold it",
                        "We found no lock on its trading pool", "Brand new (less than a day old)",
                        "The owner can still change the rules"}
    assert "pause trading and block wallets" in red["The owner can still change the rules"]["detail"]


def test_out_of_date_holder_list_is_dropped():
    old = lambda: [{"title": t, "detail": "", "severity": "high"} for t in ("Only 4 wallets hold it", "Top 10 wallets hold 100%")]  # noqa: E731
    red, _, f = _apply(red=old(), holders=4, top10_pct=100.0, wallets_tested=1402, wallets_failed=0)
    assert red == {} and f["holders"] == 1402 and f["top10_pct"] is None
    red, _, f = _apply(red=old(), holders=0)
    assert red == {} and f["holders"] is None
    assert len(_apply(red=old(), holders=81)[0]) == 2                    # nothing says it's wrong: keep the warning


def test_token_that_no_longer_trades_still_gets_the_sell_test(monkeypatch):
    seen = []

    async def scan(chain):
        return [], [], {"chain_id": "56", "holders": 700_000}

    async def no_pools(*a):
        return {}

    async def sell(contract, chain, fake):
        seen.append(chain)
        return {"wallets_tested": 1896, "wallets_failed": 549}
    monkeypatch.setattr(tc, "pools", no_pools)
    monkeypatch.setattr(tc, "sell_test", sell)
    red, green, facts, more = run(tc.gather(TOKEN, None, scan))
    assert seen == ["56"] and "chain_id" not in facts
    tc.apply(red, green, {**facts, **more}, ranked=False, has_age=False)
    assert [f["title"] for f in red] == ["29% of the wallets we tested can't sell"]


def test_heavy_sell_tax_means_you_cannot_really_sell():
    red, _, f = _apply(can_sell=True, sell_test="passed", sell_tax_pct=90.0)
    assert "Selling costs 90% of your money" in red and f["can_sell"] is False
    assert "High sell tax (15%)" in _apply(sell_test="passed", sell_tax_pct=15.0)[0]


def test_clean_checks_never_lower_the_risk_score():
    red, green, _ = _apply(can_sell=True, sell_test="passed", sell_tax_pct=0.0, buy_tax_pct=0.0, owner="none", owner_powers=[],
                           liquidity_usd=900_000, buys_24h=500, sells_24h=450, pool_locked_pct=100, pool_age_days=400)
    assert red == {} and green == []


# ------------------------------------------------------------------ when a source doesn't answer ----
@pytest.fixture(autouse=True)
def _db(mdb):
    import state
    state.set_db(mdb)


def _client(handler):
    return lambda **k: _REAL_CLIENT(transport=httpx.MockTransport(handler), **k)


def test_rate_limited_scan_is_retried_once_then_reported(monkeypatch):
    calls = []

    def busy(req):
        calls.append(1)
        return httpx.Response(200, json={"code": 4029, "message": "too many requests", "result": None})
    monkeypatch.setenv("GOPLUS_MODE", "live")
    monkeypatch.setattr(xray, "SCAN_RETRY_S", 0)
    monkeypatch.setattr(xray.httpx, "AsyncClient", _client(busy))
    assert run(xray.goplus_scan("ethereum", TOKEN)) == ([], [], {"scan_failed": True}) and len(calls) == 2

    def unknown(req):
        return httpx.Response(200, json={"code": 1, "result": {}})
    monkeypatch.setattr(xray.httpx, "AsyncClient", _client(unknown))
    assert run(xray.goplus_scan("ethereum", TOKEN)) == ([], [], None)       # nothing known is not a failure


def _coin(monkeypatch, listings=(), **c):
    import market

    async def search(q):
        return {"symbol": "ABC", "name": "Abc", "market_cap_usd": 9e8, "volume_24h_usd": 9e7, "change_24h": 1.0,
                "chain": "ethereum", "contract": TOKEN, "genesis_date": "2019-01-01", **c}

    async def lists(ex):
        return set(listings)
    monkeypatch.setattr(market, "search", search)
    monkeypatch.setattr(market, "listings", lists)

    async def scan(*a):
        return [], [], {"scan_failed": True}
    monkeypatch.setattr(xray, "goplus_scan", scan)


def test_unfinished_scan_says_so_and_is_never_safe(monkeypatch):
    _coin(monkeypatch, rank=60)
    out = run(xray.run_xray("abc"))
    assert xray.SCAN_FAILED in {f["title"] for f in out["red_flags"]}
    assert out["label"] != "safe" and out["partial"] is True and out["coin"]["security"]["scan_failed"] is True


def test_unfinished_scan_does_not_scare_people_off_an_established_coin(monkeypatch):
    _coin(monkeypatch, listings={"ABC"}, rank=15)
    out = run(xray.run_xray("abc"))
    assert xray.SCAN_FAILED in {f["title"] for f in out["red_flags"]} and out["label"] == "safe"


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json=[])])
def test_broken_sources_leave_gaps_not_errors(monkeypatch, answer):
    for n in ("HONEYPOTIS", "RUGCHECK", "DEXSCREENER"):
        monkeypatch.setenv(f"{n}_MODE", "live")
    monkeypatch.setattr(tc, "shared_client", lambda: _client(lambda req: answer)())
    assert run(tc.sell_test(TOKEN, "1")) == run(tc.solana_report("x")) == {}
    assert run(tc.pools(TOKEN, "1")) == {"pool_failed": True}
    for b in tc.BREAKERS.values():
        b.success()


def _pool_sources(monkeypatch, main, backup):
    """Live pool lookups against canned answers. `main` and `backup` are lists of responses, used in order."""
    calls = []

    def answer(req):
        which = "main" if "dexscreener" in req.url.host else "backup"
        calls.append(which)
        return {"main": main, "backup": backup}[which].pop(0)
    for n in ("DEXSCREENER", "GECKOTERMINAL"):
        monkeypatch.setenv(f"{n}_MODE", "live")
    monkeypatch.setattr(tc, "POOL_RETRY_S", 0)
    monkeypatch.setattr(tc, "shared_client", lambda: _client(answer)())
    for b in tc.BREAKERS.values():
        b.success()
    return calls


BUSY = lambda: httpx.Response(429)                                              # noqa: E731
MAIN_OK = {"pairs": [{"chainId": "ethereum", "baseToken": {"address": TOKEN}, "liquidity": {"usd": 5000},
                      "txns": {"h24": {"buys": 7, "sells": 3}}}]}
BACKUP_OK = {"data": [
    {"attributes": {"reserve_in_usd": "4200.5", "pool_created_at": "2027-01-10T08:00:00Z",
                    "transactions": {"h24": {"buys": 9, "sells": 1}}},
     "relationships": {"base_token": {"data": {"id": f"eth_{TOKEN}"}}}},
    {"attributes": {"reserve_in_usd": "999999", "transactions": {"h24": {"buys": 5, "sells": 5}}},
     "relationships": {"base_token": {"data": {"id": f"eth_{OTHER}"}}}}]}


def test_refused_pool_lookup_uses_the_backup(monkeypatch):
    calls = _pool_sources(monkeypatch, [BUSY()], [httpx.Response(200, json=BACKUP_OK)])
    p = run(tc.finish_pools(run(tc.pools(TOKEN, "1")), TOKEN, "1"))
    assert calls == ["main", "backup"]
    assert (p["liquidity_usd"], p["buys_24h"], p["sells_24h"]) == (4200, 9, 1) and "pool_failed" not in p
    got = tc.read_backup_pools(BACKUP_OK, TOKEN, "1", now=1_800_000_000)      # 15 Jan 2027, 08:00 UTC
    assert got["pool_age_days"] == 5


def test_pool_lookup_is_tried_once_more_then_reported(monkeypatch):
    calls = _pool_sources(monkeypatch, [BUSY(), httpx.Response(200, json=MAIN_OK)], [BUSY()])
    assert run(tc.finish_pools(run(tc.pools(TOKEN, "1")), TOKEN, "1"))["liquidity_usd"] == 5000
    assert calls == ["main", "backup", "main"]
    _pool_sources(monkeypatch, [BUSY(), BUSY()], [BUSY()])
    assert run(tc.finish_pools(run(tc.pools(TOKEN, "1")), TOKEN, "1")) == {"pool_failed": True}


def test_token_without_a_pool_is_not_a_failure(monkeypatch):
    calls = _pool_sources(monkeypatch, [httpx.Response(200, json={"pairs": None})], [])
    assert run(tc.finish_pools(run(tc.pools(TOKEN, "1")), TOKEN, "1")) == {} and calls == ["main"]


def test_missing_pool_check_says_nothing_about_a_big_coin():
    assert _apply(pool_failed=True)[2]["pool_failed"] is True
    red, _, f = _apply(ranked=True, pool_failed=True)
    assert red == {} and "pool_failed" not in f


def test_missing_pool_check_is_told_and_not_kept(monkeypatch):
    _coin(monkeypatch, rank=None)

    async def failed(*a):
        return {"pool_failed": True}
    monkeypatch.setattr(tc, "pools", failed)
    monkeypatch.setattr(tc, "finish_pools", failed)
    out = run(xray.run_xray("abc"))
    assert out["partial"] is True and out["coin"]["security"]["pool_failed"] is True


def test_no_source_name_reaches_the_member():
    for q in (TOKEN, OTHER, "Pepe", "9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump"):
        out = json.dumps(run(xray.run_xray(q)))
        assert not re.search(r"goplus|honeypot\.is|honeypotis|rugcheck|dex ?screener|gecko ?terminal", out, re.I), out
