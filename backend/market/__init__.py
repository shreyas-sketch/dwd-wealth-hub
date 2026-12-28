"""Crypto market data behind one interface (live public APIs or a deterministic fake).

Live sources:
  Twelve Data      prices and daily price history, when TWELVE_DATA_API_KEY is set (market/twelvedata.py).
                   MARKET_PRICE_SOURCE=coingecko|twelvedata forces one; any coin Twelve Data can't give (unknown
                   pair, out of credits, error) is fetched from CoinGecko instead, so a page never goes blank.
  CoinGecko v3     everything Twelve Data doesn't have: top coins by market cap, search and coin details,
                   contract lookup, market totals, Fear & Greed, trending (and prices/history when Twelve Data is off)
  alternative.me   Fear & Greed index, only when CoinGecko gives none
  Binance / KuCoin spot symbol lists (Early Coin Radar's new-listing diff)

`vendor_mode("market")`: live by default, fake in QA_MODE/tests, never fake in production.
Every call is cached in-process (prices 60 s, history 6 h, lists 1 h).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Optional

from core.vendors import vendor_mode

log = logging.getLogger("market")

_cache: dict[str, tuple[float, Any]] = {}
_provider = {"obj": None, "mode": None}
_td: dict = {"obj": None, "key": None}

STABLES = {"USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "USDS", "PYUSD", "USD1", "RLUSD", "BUSD", "USDD", "FRAX",
           "LUSD", "GHO", "CRVUSD", "SUSDE", "EURC", "EURT"}


def provider():
    mode = vendor_mode("market")
    if _provider["obj"] is None or _provider["mode"] != mode:
        if mode == "fake":
            from .fake import FakeMarket
            _provider["obj"] = FakeMarket()
        else:
            from .live import LiveMarket
            _provider["obj"] = LiveMarket()
        _provider["mode"] = mode
        _cache.clear()
    return _provider["obj"]


def price_source() -> str:
    """Where prices and price history come from: "fake" (QA/tests), "twelvedata" or "coingecko"."""
    if vendor_mode("market") == "fake":
        return "fake"
    key = os.environ.get("TWELVE_DATA_API_KEY", "")
    want = (os.environ.get("MARKET_PRICE_SOURCE") or "").strip().lower()
    if want == "coingecko":
        return "coingecko"
    if want == "twelvedata" and not key:
        log.warning("MARKET_PRICE_SOURCE=twelvedata but TWELVE_DATA_API_KEY is empty; using CoinGecko")
        return "coingecko"
    return "twelvedata" if key else "coingecko"


def td_provider():
    key = os.environ.get("TWELVE_DATA_API_KEY", "")
    if _td["obj"] is None or _td["key"] != key:
        from .twelvedata import TwelveDataMarket
        _td["obj"], _td["key"] = TwelveDataMarket(key), key
    return _td["obj"]


async def _fetch_prices(syms: list[str]) -> dict[str, dict]:
    if price_source() != "twelvedata":
        return await provider().prices(syms)
    got: dict[str, dict] = {}
    try:
        got = await td_provider().prices(syms)
    except Exception as e:  # noqa: BLE001 — out of credits, bad key, network: CoinGecko fills in
        log.info("Twelve Data prices failed (%s); using CoinGecko for %s", e, ",".join(syms))
    rest = [s for s in syms if s not in got]
    if rest:
        try:
            filled = await provider().prices(rest)
            got = {**got, **{k: {**v, "source": v.get("source") or "coingecko"} for k, v in filled.items()}}
        except Exception:
            if not got:
                raise
    return got


async def _fetch_history(symbol: str, days: int) -> list[tuple[str, float]]:
    if price_source() == "twelvedata":
        try:
            rows = await td_provider().history(symbol, days)
            if rows:
                return rows
        except Exception as e:  # noqa: BLE001
            log.info("Twelve Data history %s failed (%s); using CoinGecko", symbol, e)
    return await provider().history(symbol, days)


_inflight: dict[str, "asyncio.Future"] = {}
_MAX_KEYS = 5000


async def _cached(key: str, ttl: float, fn):
    """In-process cache with single-flight: when 500 requests miss the same key at once (webinar spike),
    one upstream call is made and everyone awaits it. Keeps CoinGecko's free tier (~30 calls/min) safe.
    On an upstream error, a stale value (if any) is served for up to 10× the TTL."""
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < ttl:
        return hit[1]
    fut = _inflight.get(key)
    if fut is not None:
        return await asyncio.shield(fut)
    fut = asyncio.get_event_loop().create_future()
    _inflight[key] = fut
    try:
        val = await fn()
    except Exception as e:  # noqa: BLE001
        _inflight.pop(key, None)
        if hit and now - hit[0] < ttl * 10:
            fut.set_result(hit[1])
            return hit[1]
        fut.set_exception(e)
        fut.exception()              # mark retrieved: waiters re-raise it, no "never retrieved" warning
        raise
    if len(_cache) > _MAX_KEYS:      # search keys are user input: keep memory bounded
        for k in sorted(_cache, key=lambda k: _cache[k][0])[: _MAX_KEYS // 5]:
            _cache.pop(k, None)
    _cache[key] = (time.time(), val)
    _inflight.pop(key, None)
    fut.set_result(val)
    return val


def clear_cache() -> None:
    _cache.clear()
    _inflight.clear()
    _td["obj"] = None


# Not coins a beginner gets a daily call on: wrapped or staked versions of another coin, tokenised gold, funds and
# loans. (QA 10 Nov: "Figure Heloc", a tokenised home-equity loan, was in the daily top 10.)
NOT_COINS = {"WBTC", "WETH", "STETH", "WSTETH", "WEETH", "EETH", "CBBTC", "CBETH", "RETH", "METH", "BETH", "EZETH",
             "RSETH", "SFRXETH", "TBTC", "LBTC", "SOLVBTC", "BTCB", "JITOSOL", "MSOL", "BNSOL", "JUPSOL", "WBETH",
             "XAUT", "PAXG", "BUIDL", "USYC", "OUSG", "USTB", "WTRX", "WBNB", "WAVAX", "WSOL", "WHYPE"}
# Privacy coins: several major exchanges have delisted them and Indian exchanges generally don't list them, so no
# daily call goes to webinar beginners. (QA 10 Nov: Monero entered the top 10.) Ask counsel before removing any.
PRIVACY_COINS = {"XMR", "ZEC", "DASH", "FIRO", "ARRR"}


def is_plain_coin(row: dict) -> bool:
    sym = str(row.get("symbol") or "").upper()
    if not sym or not sym.isalnum():                  # FIGR_HELOC, BSC-USD, USDC.E …
        return False
    if sym in STABLES or sym in NOT_COINS or sym in PRIVACY_COINS or "USD" in sym:   # USDS, USD1, PYUSD …
        return False
    return True


async def top_coins(n: int = 10, exclude_stables: bool = True, tradable: bool = True) -> list[dict]:
    """The n largest coins by market value that are real coins and, with `tradable`, have a USDT pair on Binance or
    KuCoin (what the app's buy features use). If the exchange lists can't be read, that check is skipped rather than
    leaving the list empty."""
    rows = await _cached(f"top:{n + 30}", 120, lambda: provider().top_coins(n + 30))
    if exclude_stables:
        rows = [r for r in rows if is_plain_coin(r)]
    if tradable:
        listed: set[str] = set()
        for venue in ("binance", "kucoin"):
            try:
                listed |= set(await listings(venue))
            except Exception:  # noqa: BLE001
                pass
        if listed:
            rows = [r for r in rows if r["symbol"] in listed]
    return rows[:n]


PRICE_TTL = 60


async def prices(symbols: list[str]) -> dict[str, dict]:
    """Per-coin cache: each coin's quote is cached on its own key, and only the coins missing from the cache are
    fetched, in one upstream call (single-flight per missing set). Before, every distinct combination of coins
    (a member's plan, a basket, a watchlist…) was its own cache key and its own CoinGecko call. A coin the upstream
    doesn't know is remembered as missing for the same TTL so it isn't re-requested on every page view."""
    syms = sorted({s.upper() for s in symbols if s and s.upper() not in ("USDT",)})
    out: dict[str, dict] = {}
    now = time.time()
    missing = []
    for s in syms:
        hit = _cache.get(f"px1:{s}")
        if hit and now - hit[0] < PRICE_TTL:
            if hit[1] is not None:
                out[s] = hit[1]
        else:
            missing.append(s)
    if missing:
        try:
            got = await _cached("px:" + ",".join(missing), PRICE_TTL, lambda: _fetch_prices(missing))
        except Exception:
            # upstream down / over budget: serve each coin's last known quote (up to 10× TTL), never re-stamped
            stale = {}
            for s in missing:
                hit = _cache.get(f"px1:{s}")
                if hit and hit[1] and now - hit[0] < PRICE_TTL * 10:
                    stale[s] = hit[1]
            if not stale and not out:
                raise
            out.update(stale)
        else:
            t = time.time()
            for s in missing:
                _cache[f"px1:{s}"] = (t, got.get(s))
                if got.get(s):
                    out[s] = got[s]
    out = dict(out)
    if any(s.upper() == "USDT" for s in symbols):
        out["USDT"] = {"symbol": "USDT", "name": "Tether", "price_usd": 1.0, "change_24h": 0.0}
    return out


async def price(symbol: str) -> Optional[float]:
    p = (await prices([symbol])).get(symbol.upper())
    return p["price_usd"] if p else None


async def history(symbol: str, days: int) -> list[tuple[str, float]]:
    """Daily closes [(YYYY-MM-DD, usd)], oldest first."""
    return await _cached(f"hist:{symbol.upper()}:{days}", 6 * 3600, lambda: _fetch_history(symbol.upper(), days))


async def ath_usd(symbol: str) -> Optional[float]:
    """Highest daily close in the last ~5½ years, for sources that don't report an all-time high (Twelve Data).
    A daily close is a little below the intraday peak, which is fine for "x% below its high"."""
    rows = await history(symbol, 2000)
    return max((p for _, p in rows), default=None)


async def monthly_closes(symbol: str, years: int) -> list[tuple[str, float]]:
    """[(YYYY-MM, close of the month's last day)] for the last `years` years + the current month.

    Daily history from the price source first. CoinGecko's free and demo keys serve only the last 365 days (it answers
    401 for What If's 3 and 5 years — Day 1 test, 4 Dec), so when that fails or comes back short, the months come
    from Binance's public monthly candles instead (no key, no CoinGecko budget)."""
    n = years * 12 + 1
    try:
        daily = await history(symbol, years * 366 + 31)
    except Exception as e:  # noqa: BLE001
        log.info("history %s for %d years failed (%s); trying exchange monthly closes", symbol, years, e)
        daily = []
    months: dict[str, float] = {}
    for d, px in daily:
        months[d[:7]] = px
    rows = list(months.items())[-n:]
    if len(rows) >= n:
        return rows
    ex = await exchange_monthly(symbol, n)
    return ex if len(ex) > len(rows) else rows


async def exchange_monthly(symbol: str, months: int) -> list[tuple[str, float]]:
    """[(YYYY-MM, close)] from the exchanges' public monthly candles, oldest first, cached 6 hours; [] if unavailable.
    The current month's candle is still open, so its close is the latest price (same as the daily-history path)."""
    p = provider()
    if not hasattr(p, "exchange_monthly"):
        return []
    try:
        return await _cached(f"xm:{symbol.upper()}:{months}", 6 * 3600, lambda: p.exchange_monthly(symbol, months))
    except Exception:  # noqa: BLE001
        return []


async def search(query: str) -> Optional[dict]:
    q = (query or "").strip()
    return await _cached(f"search:{q.lower()}", 600, lambda: _search(q)) if q else None


# --- Coin lookup that spares CoinGecko (workshop 4–6 Dec: hundreds of people X-Ray coins in the same minute) ----
# A free/demo key allows ~12 calls a minute per worker. So: names and symbols of the top 250 coins are matched
# against one cached /coins/markets list (no /search call), and a coin's slow-changing details (description, supply,
# chain, age) are kept in Mongo for every worker to share, with the fresh price from that list laid on top.
NAME_IDS = {"bitcoin": "bitcoin", "ethereum": "ethereum", "ether": "ethereum", "solana": "solana", "ripple": "ripple",
            "xrp": "ripple", "bnb": "binancecoin", "binance coin": "binancecoin", "kucoin": "kucoin-shares",
            "kucoin token": "kucoin-shares", "kcs": "kucoin-shares", "tron": "tron", "layerzero": "layerzero",
            # Day 1 test (3 Dec): "Binance coin" lost its " coin" and found the meme coin 币安人生; "Polygon" found a
            # leveraged index token and "A16Z" (slide 71's AI meme coin, ai16z, now ElizaOS) found "a16z AI Dog". All
            # three were labelled "likely scam" or a meme coin.
            "binance": "binancecoin", "polygon": "polygon-ecosystem-token", "matic": "polygon-ecosystem-token",
            "polygon matic": "polygon-ecosystem-token", "a16z": "elizaos",
            # Names CoinGecko's search misses (Day 1 test): the full name of FLOKI, "Ripple XRP", and the deck's coins
            # written in Hindi.
            "floki inu": "floki", "ripple xrp": "ripple", "xrp ripple": "ripple", "बिटकॉइन": "bitcoin",
            "बिटकोइन": "bitcoin", "इथेरियम": "ethereum", "सोलाना": "solana", "एक्सआरपी": "ripple", "बीएनबी": "binancecoin"}
TOP_N = 250
DETAIL_TTL = 6 * 3600          # description, supply, chain, age: safe to reuse for hours
DETAIL_TTL_NO_PRICE = 900      # coins outside the top 250 have no fresh price to lay on top, so refetch sooner
ID_TTL = 24 * 3600
_CONTRACT = __import__("re").compile(r"^(0x[0-9a-fA-F]{40}|[1-9A-HJ-NP-Za-km-z]{32,44})$")


async def _shared_get(key: str, ttl: Optional[float]):
    """A value another worker already fetched (Mongo `coin_cache`); ttl None = any age (fallback on errors)."""
    try:
        from state import db
        doc = await db().coin_cache.find_one({"_id": key})
    except Exception:  # noqa: BLE001 — no database bound (scripts) or Mongo hiccup: just fetch
        return None
    if doc and (ttl is None or time.time() - float(doc.get("at") or 0) < ttl):
        return doc.get("data")
    return None


async def _shared_put(key: str, data) -> None:
    try:
        from state import db
        await db().coin_cache.replace_one({"_id": key}, {"_id": key, "data": data, "at": time.time()}, upsert=True)
    except Exception:  # noqa: BLE001
        pass


async def top_rows() -> list[dict]:
    """The top 250 coins (one CoinGecko call, cached 5 minutes, last good copy kept in Mongo for up to 6 hours so a
    CoinGecko cool-down or a restart doesn't break coin lookups); [] when none can be read."""
    async def fetch():
        rows = await provider().top_coins(TOP_N)
        if rows:
            await _shared_put("top", rows)
        return rows
    try:
        return await _cached(f"top:{TOP_N}", 300, fetch)
    except Exception:  # noqa: BLE001
        return await _shared_get("top", 6 * 3600) or []


async def category_top(category: str, n: int = 10) -> list[dict]:
    """The n largest coins of one CoinGecko category (NFT & Game Finder: "gaming"). One CoinGecko call, cached
    15 minutes; the last good copy is kept in Mongo for up to 6 hours, so a CoinGecko cool-down shows slightly old
    prices instead of an empty list. [] when nothing can be read."""
    p = provider()
    if not hasattr(p, "category_coins"):
        return []

    async def fetch():
        rows = [r for r in await p.category_coins(category, n + 10) if r and is_plain_coin(r)][:n]
        if rows:
            await _shared_put(f"cat:{category}", rows)
        return rows
    try:
        return (await _cached(f"cat:{category}:{n}", 900, fetch))[:n]
    except Exception:  # noqa: BLE001
        return (await _shared_get(f"cat:{category}", 6 * 3600) or [])[:n]


def match_row(q: str, rows: list[dict]) -> Optional[dict]:
    """The coin a person means by 'eth', 'Ethereum', 'ripple' or 'kucoin', from the top-coins list (largest first)."""
    ql = " ".join(q.lower().split())
    want = NAME_IDS.get(ql)
    if want:
        hit = next((r for r in rows if r.get("id") == want), None)
        if hit:
            return hit
    for field in ("symbol", "name", "id"):
        hit = next((r for r in rows if (r.get(field) or "").lower() == ql), None)
        if hit:
            return hit
    return None


def _edits(a: str, b: str, cap: int) -> int:
    """Levenshtein distance, giving up past `cap`."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def fuzzy_row(q: str, rows: list[dict]) -> Optional[dict]:
    """A misspelt top-250 name: 'etherium', 'solona', 'bitcon' (Day 1 test: these said "not found" or found the meme
    coin BitCone). Names only, five letters or more, one letter off (two from eight letters); the biggest coin wins."""
    ql = " ".join(q.lower().split())
    if len(ql) < 5 or not ql.replace(" ", "").isalpha():
        return None
    cap = 2 if len(ql) >= 8 else 1
    for r in rows:                                   # largest first
        for field in ("name", "id"):
            v = (r.get(field) or "").lower()
            if v and _edits(ql, v, cap) <= cap:
                return r
    return None


async def coin_detail(cid: str, row: Optional[dict] = None) -> Optional[dict]:
    p = provider()
    key = f"detail:{cid}"
    static = await _shared_get(key, DETAIL_TTL if row else DETAIL_TTL_NO_PRICE)
    if static is None:
        try:
            static = await p.detail(cid)
        except Exception:  # noqa: BLE001 — rate-limited or down: an older copy beats an error on screen
            static = await _shared_get(key, None)
            if static is None and row:
                # Still answer from the top-coins list (price, size, supply); only the description and age are missing.
                static = {**{k: row.get(k) for k in ("id", "symbol", "name", "circulating_supply", "total_supply",
                                                      "max_supply")},
                          "chain": None, "contract": None, "genesis_date": None, "categories": [], "description": "",
                          "homepage": None, "partial": True}
            if static is None:
                raise
        else:
            if static:
                await _shared_put(key, static)
    if not static:
        return None
    out = dict(static)
    for k in ("price_usd", "market_cap_usd", "volume_24h_usd", "change_24h", "rank", "ath_usd"):
        if row and row.get(k) is not None:
            out[k] = row[k]
    return out


async def _search(q: str) -> Optional[dict]:
    p = provider()
    if not hasattr(p, "detail") or _CONTRACT.match(q) and not q.isalpha():
        return await p.search(q)                # fake market, or a contract address
    rows = await top_rows()
    row = match_row(q, rows)
    cid = row.get("id") if row else None
    if not cid:
        ql = " ".join(q.lower().split())
        row = None if NAME_IDS.get(ql) else fuzzy_row(q, rows)
        cid = NAME_IDS.get(ql) or (row or {}).get("id") or await _shared_get(f"id:{ql}", ID_TTL)
        if not cid:
            cid = await p.search_id(q)
            if cid:
                await _shared_put(f"id:{ql}", cid)
    return await coin_detail(cid, row) if cid else None


async def exchange_daily(symbol: str, days: int) -> list[tuple[str, float]]:
    """Daily closes from the exchanges' public price feeds (Binance, else KuCoin), cached 1 hour; [] if not listed."""
    p = provider()
    if not hasattr(p, "exchange_daily"):
        return []
    try:
        return await _cached(f"xd:{symbol.upper()}:{days}", 3600, lambda: p.exchange_daily(symbol, days))
    except Exception:  # noqa: BLE001
        return []


async def public_treasury(cid: str) -> Optional[dict]:
    """{total_holdings, pct_of_supply, companies: [{name, holdings}]} for bitcoin / ethereum; None for other coins."""
    if cid not in ("bitcoin", "ethereum"):
        return None
    p = provider()
    if not hasattr(p, "public_treasury"):
        return None

    async def fetch():
        hit = await _shared_get(f"treasury:{cid}", 24 * 3600)
        if hit:
            return hit
        d = await p.public_treasury(cid)
        out = {"total_holdings": d.get("total_holdings"),
               "pct_of_supply": round(sum(float(c.get("percentage_of_total_supply") or 0) for c in d.get("companies") or []), 2),
               "count": len(d.get("companies") or []),
               "companies": [{"name": c.get("name"), "holdings": c.get("total_holdings")} for c in (d.get("companies") or [])[:3]]}
        await _shared_put(f"treasury:{cid}", out)
        return out
    try:
        return await _cached(f"treasury:{cid}", 3600, fetch)
    except Exception:  # noqa: BLE001
        return None


async def global_stats() -> dict:
    return await _cached("global", 300, lambda: provider().global_stats())


async def fear_greed() -> dict:
    """CoinGecko's index, from the same cached call as the market totals (28 Dec: it has to match CoinGecko's site).
    Alternative.me's index, which scores differently, stands in only when CoinGecko gives none."""
    try:
        fg = (await global_stats()).get("fear_greed")
    except Exception:  # noqa: BLE001
        fg = None
    if fg:
        return fg
    log.warning("no Fear & Greed from CoinGecko: using alternative.me")
    return await _cached("fng", 1800, lambda: provider().fear_greed())


async def trending() -> list[dict]:
    return await _cached("trending", 900, lambda: provider().trending())


async def listings(venue: str) -> list[str]:
    return await _cached(f"list:{venue}", 3600, lambda: provider().listings(venue))
