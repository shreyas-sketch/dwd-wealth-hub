"""NFT & Game Finder (₹2,000 plan and up): two lists the team keeps, each checked by Coin X-Ray.

Games tab   Crypto games people can play to earn. Each game: the chain, the type of game, where it runs (phone,
            computer, browser), what it costs to start (free, needs an NFT, needs tokens), how you earn, the game
            coin's live price in rupees, an X-Ray of the site and of the coin, and steps to start that the member
            ticks off. Below the list: today's biggest gaming coins by size, in rupees (CoinGecko's gaming category).
NFTs tab    NFT collections worth knowing. Each: chain, marketplace (Magic Eden, OpenSea, Tensor), what holders
            get, a risk note, and the floor (the cheapest one on sale) in its own coin and in rupees. A Solana
            collection with a Magic Eden symbol gets its floor live from Magic Eden; for the rest the team types it
            in. Below the list: "Trending on Magic Eden today".

games            {_id, name, chain, genre, platforms [phone|computer|browser], start_cost free|nft|tokens, cost_note,
                  earn, coin, link, link_verified (the link is the coin's official site per CoinGecko), description,
                  risk_note, status live|hidden, steps [{id, text}], xray_site {label, score}, xray_coin {label, score},
                  xray (the riskier of the two), checked_at, created_at, updated_at}
game_progress    {_id "<uid>:<game_id>", user_id, game_id, done_steps [step ids]}
nft_collections  {_id, name, chain, marketplace magiceden|opensea|tensor|other, me_symbol, link, holders_get,
                  risk_note, description, floor, floor_unit (typed in by the team), status live|hidden,
                  xray {label, score}, checked_at, created_at, updated_at}

Magic Eden is its own data source: vendor "magiceden" (MAGICEDEN_MODE=live|fake|off) plus the switch
Admin › Features › "Magic Eden live data". Off, or not answering: the team's lists still show, with the floor the team
typed in, and the trending list is left out.

Checked from outside on 5 Dec 2026 (the build machine cannot call it, so check once from the live server):
  GET /v2/collections/{symbol}/stats        → {symbol, floorPrice, listedCount, avgPrice24hr, volume7d}, prices in
                                              lamports (1 SOL = 1,000,000,000 lamports). Answered for mad_lads,
                                              solana_monkey_business and claynosaurz.
  GET /v2/marketplace/popular_collections   → answered an EMPTY list for 1d and 7d that day. The trending block only
                                              shows when Magic Eden sends rows, so an empty answer hides it.
"""
from __future__ import annotations

import asyncio
import os
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import market
import plans
from core.deps import user_dep
from core.flags import is_on
from core.http import RateLimited, TokenBucket, shared_client, wait_budget
from core.vendors import vendor_mode
from features.airdrops import StepDef, StepIn, reconcile_steps
from growth import events
from growth.clock import utcnow
from state import db
from util import iso, smart_round

router = APIRouter(tags=["nftgames"])

FEATURE = "nftgames"
ME = os.environ.get("MAGICEDEN_BASE_URL", "https://api-mainnet.magiceden.dev/v2").rstrip("/")
ME_SITE = "https://magiceden.io/marketplace/"
LAMPORTS = 1_000_000_000
STATS_TTL, TRENDING_TTL = 600, 900
# Magic Eden's public API allows about 2 calls a second without a key; stay well under it.
ME_BUCKET = TokenBucket(60, 60.0, burst=20, name="magiceden")
_client = None                      # tests put a mocked httpx client here
_SYMBOL = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
PLATFORMS = ("phone", "computer", "browser")
MARKETPLACES = {"magiceden": "Magic Eden", "opensea": "OpenSea", "tensor": "Tensor", "other": "Other"}

# ---------------------------------------------------------------- game tokens for the member's plan ----
# 8 game coins picked for the risk level of the member's plan, like the Airdrop Finder. Only real games and gaming
# networks: CoinGecko's "gaming" group is broad (6 Dec 2026, its top 10 had a casino token RLB, the meme coin FLOKI,
# Bitcoin mining GOMINING and a GPS network GEOD). Keyed by CoinGecko id, not ticker, so a same-ticker coin can't slip
# in. Every one was in CoinGecko's top 250 gaming coins that day, so one CoinGecko call covers them.
GAME_TOKENS: dict[str, str] = {
    "beam-2": "A blockchain made for games",
    "decentraland": "Decentraland's virtual world",
    "axie-infinity": "Axie Infinity's main coin",
    "the-sandbox": "The Sandbox's virtual world",
    "immutable-x": "A blockchain for games such as Gods Unchained",
    "gala": "Gala Games' coin",
    "enjincoin": "A network for game items",
    "ronin": "The blockchain behind Axie Infinity and Pixels",
    "wemix-token": "A game platform from the Korean studio Wemade",
    "catizen": "A cat game played inside Telegram",
    "nexpace": "MapleStory Universe's coin, from Nexon",
    "yield-guild-games": "A guild of players across many games",
    "illuvium": "Illuvium's coin",
    "big-time": "Big Time's coin",
    "wax": "A blockchain for games and NFTs",
    "stepn": "STEPN, an app that pays you to walk",
    "smooth-love-potion": "Axie Infinity's reward coin",
    "xai-blockchain": "A blockchain made for games",
    "portal-2": "A hub for many crypto games",
    "endurance": "Fusionist, a robot strategy game",
    "my-neighbor-alice": "My Neighbor Alice, a farming game",
    "gods-unchained": "Gods Unchained's coin",
    "echelon-prime": "The Parallel card game's coin",
    "alien-worlds": "Alien Worlds' coin",
    "gunz": "Off The Grid's coin",
    "heroes-of-mavia": "Heroes of Mavia's coin",
    "pixels": "Pixels' coin",
    # added 6 Dec so each risk level can have its own 8 (24 coins, none twice): real games, on Binance or KuCoin
    "superfarm": "SuperVerse, a hub of crypto games",
    "notcoin": "Notcoin, a tap game played inside Telegram",
    "hamster-kombat": "Hamster Kombat, a game played inside Telegram",
    "world-of-dypians": "World of Dypians, an online world game",
    "nakamoto-games": "Nakamoto Games, a site of play-to-earn games",
}
# Exchange tickers that differ from CoinGecko's (Binance lists Beam as BEAMX).
EXCHANGE_TICKERS = {"BEAM": ("BEAM", "BEAMX")}
GAMING_POOL = 240            # how many of CoinGecko's gaming coins to look through (one call, up to 250)
TOKENS_SHOWN = 8
# Risk of one game coin, from its size and trading (USD). Game coins were all under $200M on 6 Dec 2026.
LOW_CAP, LOW_VOL, MEDIUM_CAP = 25e6, 1e6, 8e6
MIN_CAP, MIN_VOL = 1e6, 2e5  # smaller or quieter than this is too hard to buy and sell: not shown at all
TOKEN_RISK_TEXT = {
    "safe": "the 8 largest, most traded game coins",
    "moderate": "the next 8: mid-size game coins",
    "aggressive": "the 8 smallest game coins: bigger swings both ways",
}
RISK_LEVELS = ("safe", "moderate", "aggressive")


def token_risk(r: dict) -> str:
    cap, vol = r.get("market_cap_usd") or 0, r.get("volume_24h_usd") or 0
    if cap >= LOW_CAP and vol >= LOW_VOL:
        return "low"
    return "medium" if cap >= MEDIUM_CAP else "high"


def token_pool(rows: list[dict], binance: Optional[set], kucoin: Optional[set],
               team_coins: frozenset = frozenset()) -> list[dict]:
    """Every game coin that can be shown, safest first. A coin must be a known game coin (or a team-listed game's
    coin), be on Binance or KuCoin with a USDT pair, and be big and traded enough to sell. When the exchange lists
    can't be read (None), that check is skipped rather than showing nothing."""
    pool = []
    for r in rows:
        sym = (r.get("symbol") or "").upper()
        if not (r.get("id") in GAME_TOKENS or sym in team_coins) or not r.get("price_usd"):
            continue
        if (r.get("market_cap_usd") or 0) < MIN_CAP or (r.get("volume_24h_usd") or 0) < MIN_VOL:
            continue
        tickers = EXCHANGE_TICKERS.get(sym, (sym,))
        venues = [name for name, lst in (("Binance", binance), ("KuCoin", kucoin)) if lst is not None and any(t in lst for t in tickers)]
        if (binance is not None or kucoin is not None) and not venues:
            continue
        ath = r.get("ath_usd")
        pool.append({**r, "symbol": sym, "risk": token_risk(r), "venues": venues,
                     "what": GAME_TOKENS.get(r.get("id")),
                     # int() rounds toward zero: 99.6% down reads "99% below", not "100%" (worthless)
                     "from_high_pct": int((r["price_usd"] / ath - 1) * 100) if ath else None})
    # Lower risk first, then medium, then higher; within each, largest first, but a coin that trades under $1M a day
    # goes to the end of its group (6 Dec: WEMIX, big but $0.4M a day on one exchange, is not a safe pick).
    rank = {"low": 0, "medium": 1, "high": 2}
    pool.sort(key=lambda r: (rank[r["risk"]], (r.get("volume_24h_usd") or 0) < LOW_VOL, -(r.get("market_cap_usd") or 0)))
    return pool


def split_tokens(pool: list[dict], n: int = TOKENS_SHOWN) -> dict[str, list[dict]]:
    """8 coins for each risk level, no coin in two lists (6 Dec: the user asked for 8 per appetite, all different).
    Safe: the 8 safest. Aggressive: 8 of the riskiest, the well-traded ones first (easier to sell). Moderate: the
    next 8 after Safe. Coins left between them are not shown. With fewer than 24 coins, Moderate and Aggressive share
    what is left after Safe."""
    rank = {"low": 0, "medium": 1, "high": 2}
    safe, rest = pool[:n], pool[n:]
    k = min(n, (len(rest) + 1) // 2)
    aggressive = sorted(rest, key=lambda r: (-rank[r["risk"]], (r.get("volume_24h_usd") or 0) < LOW_VOL,
                                              -(r.get("market_cap_usd") or 0)))[:k]
    moderate = [r for r in rest if r not in aggressive][:n]
    return {"safe": safe, "moderate": moderate, "aggressive": aggressive}


def pick_tokens(rows: list[dict], binance: Optional[set], kucoin: Optional[set], risk: str,
                team_coins: frozenset = frozenset(), n: int = TOKENS_SHOWN) -> list[dict]:
    """The n game coins for one risk level (moderate for anything else)."""
    return split_tokens(token_pool(rows, binance, kucoin, team_coins), n).get(risk if risk in RISK_LEVELS else "moderate", [])


async def _listing(venue: str) -> Optional[set]:
    try:
        return set(await market.listings(venue))
    except Exception:  # noqa: BLE001 — an exchange list we can't read must not empty the section
        return None


GAME_TIPS = [
    "Use a separate wallet only for games. Keep in it only what the game needs.",
    "No real game asks for your seed phrase or private key. Anyone who asks for it is stealing.",
    "Start with the free version. Buy a game NFT or game tokens only after you have played for a few weeks.",
    "Open a game from its official site, never from a link in a DM, a Telegram group or an ad.",
    "Game coins fall hard when players leave. Treat what you earn as a bonus, not as a salary.",
]
NFT_TIPS = [
    "Beware of \"free mint\" messages in DMs, on Telegram or on X. Open the marketplace yourself, never from a link someone sends.",
    "Check the collection's name and its verified mark on the marketplace. Copies of famous collections are common.",
    "Use a separate wallet for NFTs, and never approve a request you do not understand.",
    "The floor is the lowest asking price, not a promise that someone will buy yours at that price.",
    "An NFT can be hard to sell and can go to zero. Put in only money you can afford to lose.",
]


def clean_link(v):
    """Links are shown as buttons, so only real web addresses are saved."""
    v = (v or "").strip()
    if not v:
        return None
    if not re.match(r"^https?://[^\s]+$", v, re.I):
        raise ValueError("The link must start with http:// or https://")
    return v


class GameIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    chain: Optional[str] = Field(None, max_length=30)
    genre: Optional[str] = Field(None, max_length=40)                     # the type of game: "Farming", "Card battles"
    platforms: list[str] = Field(default_factory=list, max_length=3)
    start_cost: str = Field("free", pattern="^(free|nft|tokens)$")
    cost_note: Optional[str] = Field(None, max_length=160)                # "Free to play. Land NFTs are optional."
    earn: Optional[str] = Field(None, max_length=240)                     # how you earn, in one or two lines
    coin: Optional[str] = Field(None, max_length=15)
    link: Optional[str] = Field(None, max_length=300)
    description: Optional[str] = Field(None, max_length=800)
    risk_note: Optional[str] = Field(None, max_length=300)
    status: str = Field("live", pattern="^(live|hidden)$")
    steps: list[StepDef] = Field(default_factory=list, max_length=30)

    @field_validator("link")
    @classmethod
    def _link(cls, v):
        return clean_link(v)

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, v):
        bad = [p for p in v if p not in PLATFORMS]
        if bad:
            raise ValueError("Where it runs must be phone, computer or browser.")
        return [p for p in PLATFORMS if p in v]                           # no repeats, always the same order


class CollectionIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    chain: Optional[str] = Field(None, max_length=30)
    marketplace: str = Field("magiceden", pattern="^(magiceden|opensea|tensor|other)$")
    # The collection's name in its Magic Eden address (magiceden.io/marketplace/<symbol>), Solana collections only.
    me_symbol: Optional[str] = Field(None, max_length=80)
    link: Optional[str] = Field(None, max_length=300)
    holders_get: Optional[str] = Field(None, max_length=300)
    risk_note: Optional[str] = Field(None, max_length=300)
    description: Optional[str] = Field(None, max_length=800)
    floor: Optional[float] = Field(None, ge=0, le=1_000_000_000)          # typed in by the team when there is no live floor
    floor_unit: Optional[str] = Field(None, max_length=6)                 # the coin the floor is quoted in: ETH, SOL, BTC
    status: str = Field("live", pattern="^(live|hidden)$")

    @field_validator("link")
    @classmethod
    def _link(cls, v):
        return clean_link(v)

    @field_validator("me_symbol")
    @classmethod
    def _symbol(cls, v):
        v = (v or "").strip()
        if not v:
            return None
        if not _SYMBOL.match(v):
            raise ValueError("The Magic Eden symbol is the last part of the collection's Magic Eden address, e.g. mad_lads.")
        return v

    @field_validator("floor_unit")
    @classmethod
    def _unit(cls, v):
        v = (v or "").strip().upper()
        if v and not v.isalnum():
            raise ValueError("The floor's coin is a symbol such as ETH or SOL.")
        return v or None


# ---------------------------------------------------------------- Magic Eden ----
def magic_eden_mode() -> str:
    """live | fake | off. Off when the vendor is off or the admin switch is off."""
    mode = vendor_mode("magiceden")
    return "off" if mode == "off" or not is_on("NFT_MAGICEDEN") else mode


def sol(v) -> Optional[float]:
    """Magic Eden sends prices in lamports."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f / LAMPORTS if f > 0 else None


async def _me_get(path: str, params: Optional[dict] = None):
    await ME_BUCKET.acquire(wait_budget(3.0))
    c = _client or shared_client()
    r = await c.get(f"{ME}{path}", params=params, headers={"accept": "application/json"}, timeout=10)
    if r.status_code == 429:
        ME_BUCKET.cool_down(60)
        raise RateLimited("magic eden answered 429")
    r.raise_for_status()
    return r.json()


def read_stats(d) -> Optional[dict]:
    """A collection's stats as Magic Eden sends them → {amount (SOL), listed, volume_7d (SOL)}; None without a floor."""
    if not isinstance(d, dict):
        return None
    floor = sol(d.get("floorPrice"))
    if not floor:
        return None
    listed = d.get("listedCount")
    vol = sol(d.get("volume7d"))
    return {"amount": smart_round(floor), "unit": "SOL", "source": "magiceden",
            "listed": int(listed) if isinstance(listed, (int, float)) else None,
            "volume_7d": round(vol, 1) if vol else None}


def read_popular(rows) -> list[dict]:
    """Magic Eden's popular collections → [{symbol, name, floor_sol}], bad rows dropped."""
    out = []
    for it in rows if isinstance(rows, list) else []:
        if not isinstance(it, dict):
            continue
        sym, name, floor = str(it.get("symbol") or ""), str(it.get("name") or "").strip(), sol(it.get("floorPrice"))
        if not _SYMBOL.match(sym) or not name or not floor:
            continue
        out.append({"symbol": sym, "name": name[:60], "floor_sol": smart_round(floor), "link": ME_SITE + sym})
    return out[:8]


def _fake_stats(symbol: str) -> dict:
    from growth.clock import IST
    from market.fake import _rng
    r = _rng("magiceden", symbol, utcnow().astimezone(IST).strftime("%Y-%m-%d"))
    floor = round(10 ** r.uniform(-0.3, 1.7), 2)                          # 0.5 to 50 SOL
    return {"symbol": symbol, "floorPrice": int(floor * LAMPORTS), "listedCount": r.randint(40, 900),
            "avgPrice24hr": int(floor * 1.05 * LAMPORTS), "volume7d": int(floor * r.randint(20, 400) * LAMPORTS)}


def _fake_popular() -> list[dict]:
    names = [("sample_apes", "Sample Apes"), ("demo_dragons", "Demo Dragons"), ("test_foxes", "Test Foxes"),
             ("sample_robots", "Sample Robots"), ("demo_cats", "Demo Cats")]
    return [{"symbol": s, "name": n, "floorPrice": _fake_stats(s)["floorPrice"]} for s, n in names]


async def live_floor(symbol: Optional[str]) -> Optional[dict]:
    """The floor of one Solana collection from Magic Eden, cached 10 minutes. None when Magic Eden is off, does not
    know the symbol or does not answer (the caller then shows the floor the team typed in)."""
    mode = magic_eden_mode()
    if mode == "off" or not symbol or not _SYMBOL.match(symbol):
        return None
    if mode == "fake":
        return read_stats(_fake_stats(symbol))
    try:
        return read_stats(await market._cached(f"me:stats:{symbol}", STATS_TTL,
                                               lambda: _me_get(f"/collections/{symbol}/stats")))
    except Exception:  # noqa: BLE001 — one collection Magic Eden cannot serve must not break the page
        return None


async def trending() -> list[dict]:
    """"Trending on Magic Eden today", cached 15 minutes. [] when off, empty or not answering."""
    mode = magic_eden_mode()
    if mode == "off":
        return []
    if mode == "fake":
        return read_popular(_fake_popular())
    try:
        return read_popular(await market._cached("me:popular", TRENDING_TTL,
                                                 lambda: _me_get("/marketplace/popular_collections", {"timeRange": "1d"})))
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- prices in rupees ----
async def _rate() -> float:
    from crypto.fx import usd_inr
    return (await usd_inr(db()))[0]


async def _prices(symbols: list[str]) -> dict[str, dict]:
    syms = sorted({s.upper() for s in symbols if s})
    if not syms:
        return {}
    try:
        return await market.prices(syms)
    except Exception:  # noqa: BLE001 — price sites busy: the lists still show, without prices
        return {}


def _money(p: Optional[dict], rate: float) -> Optional[dict]:
    if not p or not p.get("price_usd"):
        return None
    return {"usd": smart_round(p["price_usd"]), "inr": smart_round(p["price_usd"] * rate), "change_24h": p.get("change_24h")}


# ---------------------------------------------------------------- views ----
def game_public(g: dict, done: Optional[list] = None, price: Optional[dict] = None) -> dict:
    steps = g.get("steps") or []
    out = {"id": g["_id"], "name": g["name"], "chain": g.get("chain"), "genre": g.get("genre"),
           "platforms": g.get("platforms") or [], "start_cost": g.get("start_cost") or "free",
           "cost_note": g.get("cost_note"), "earn": g.get("earn"), "coin": g.get("coin"), "link": g.get("link"),
           "link_verified": bool(g.get("link_verified")), "description": g.get("description"),
           "risk_note": g.get("risk_note"), "status": g.get("status", "live"), "steps": steps,
           "xray": g.get("xray"), "xray_site": g.get("xray_site"), "xray_coin": g.get("xray_coin"),
           "checked_at": iso(g.get("checked_at")), "updated_at": iso(g.get("updated_at"))}
    if done is not None:
        ids = {s["id"] for s in steps}
        out["done_steps"] = [i for i in done if i in ids]
        out["price"] = price
        _withhold(out, g.get("xray_site"))
    return out


def _withhold(item: dict, x: Optional[dict]) -> dict:
    """Members never get a button to a link Coin X-Ray calls a likely scam (a typo or a hijacked site in the team's
    list must not send anyone there). The card says the link was removed; the team still sees it in the admin."""
    blocked = bool(x and x.get("label") == "likely_scam" and item.get("link"))
    item["link_blocked"] = blocked
    if blocked:
        item["link"] = None
    return item


def collection_public(c: dict) -> dict:
    return {"id": c["_id"], "name": c["name"], "chain": c.get("chain"), "marketplace": c.get("marketplace") or "other",
            "marketplace_name": MARKETPLACES.get(c.get("marketplace") or "other", "Other"),
            "me_symbol": c.get("me_symbol"), "link": c.get("link"), "holders_get": c.get("holders_get"),
            "risk_note": c.get("risk_note"), "description": c.get("description"), "floor": c.get("floor"),
            "floor_unit": c.get("floor_unit"), "status": c.get("status", "live"), "xray": c.get("xray"),
            "checked_at": iso(c.get("checked_at")), "updated_at": iso(c.get("updated_at"))}


def _floor(c: dict, live: Optional[dict], px: dict, rate: float) -> Optional[dict]:
    """The floor a member sees: live from Magic Eden when there is one, else what the team typed in. Rupees from the
    floor coin's live price; no rupee figure when that coin's price cannot be read."""
    f = live or ({"amount": smart_round(c["floor"]), "unit": c.get("floor_unit") or "SOL", "source": "team",
                  "as_of": iso(c.get("updated_at"))} if c.get("floor") else None)
    if not f:
        return None
    usd = (px.get(f["unit"]) or {}).get("price_usd")
    return {**f, "inr": smart_round(f["amount"] * usd * rate) if usd else None}


# ---------------------------------------------------------------- collection risk ----
# 6 Dec 2026: every collection showed "Link X-Ray: Looks safe · 7". That checked only the link, and every link goes to
# Magic Eden or OpenSea, so all scored the same. The collection's own risk now comes from how it trades on Magic Eden:
# how much changed hands this week, about how many sold, and how many are on sale against that (weeks to sell them).
NFT_LOW_INR, NFT_HIGH_INR = 10e5, 2e5           # weekly trading: ₹10 lakh+ is busy, under ₹2 lakh is thin
NFT_LOW_SOL, NFT_HIGH_SOL = 180, 36            # the same in SOL, when the rupee rate is missing (SOL ≈ ₹5,500)
NFT_MAX_WEEKS = 4                              # more than 4 weeks of listings: sellers queue


def rate_collection(f: Optional[dict], sol_inr: Optional[float]) -> Optional[dict]:
    """Lower / medium / higher risk for a collection with live Magic Eden numbers; None without them (OpenSea, or a
    floor the team typed in)."""
    if not f or f.get("source") != "magiceden" or not f.get("amount") or f.get("volume_7d") is None:
        return None
    vol, listed = float(f["volume_7d"]), f.get("listed")
    sold = int(round(vol / f["amount"]))
    weeks = round(listed / sold, 1) if sold and listed is not None else None
    vol_inr = vol * sol_inr if sol_inr else None
    busy = vol_inr >= NFT_LOW_INR if vol_inr is not None else vol >= NFT_LOW_SOL
    thin = vol_inr < NFT_HIGH_INR if vol_inr is not None else vol < NFT_HIGH_SOL
    if thin or sold < 3:
        risk = "high"
    elif busy and weeks is not None and weeks <= NFT_MAX_WEEKS:
        risk = "low"
    else:
        risk = "medium"
    return {"risk": risk, "sold_week": sold, "listed": listed, "weeks_of_listings": weeks,
            "volume_7d_inr": smart_round(vol_inr) if vol_inr else None}


# ---------------------------------------------------------------- member API ----
@router.get("/nftgames/games")
async def games(user: dict = Depends(user_dep())):
    await plans.require(db(), user, FEATURE)
    uid = str(user["_id"])
    rows = [g async for g in db().games.find({"status": {"$ne": "hidden"}}).sort("created_at", 1)]
    prog = {p["game_id"]: p.get("done_steps", []) async for p in db().game_progress.find({"user_id": uid})}
    from features.airdrops import member_risk
    rate, px, top, bn, kc, me = await asyncio.gather(
        _rate(), _prices([g.get("coin") for g in rows]), market.category_top("gaming", GAMING_POOL),
        _listing("binance"), _listing("kucoin"), member_risk(uid))
    # A game coin the price lookup missed (e.g. just after a restart) takes its price from the gaming list.
    by_sym = {(r.get("symbol") or "").upper(): r for r in top}
    for g in rows:
        sym = (g.get("coin") or "").upper()
        if sym and sym not in px and sym in by_sym:
            px[sym] = by_sym[sym]
    order = {"free": 0, "tokens": 1, "nft": 2}
    items = [game_public(g, prog.get(g["_id"], []), _money(px.get((g.get("coin") or "").upper()), rate)) for g in rows]
    items.sort(key=lambda x: order.get(x["start_cost"], 3))               # free to start first; stable within a group
    risk = me["risk"] if me else "moderate"
    if risk not in RISK_LEVELS:
        risk = "moderate"
    team = frozenset((g.get("coin") or "").upper() for g in rows if g.get("coin"))

    def coin(r):
        return {"symbol": r["symbol"], "name": r.get("name"), "what": r.get("what"), "risk": r["risk"],
                "venues": r["venues"], "from_high_pct": r.get("from_high_pct"), "market_cap_usd": r.get("market_cap_usd"),
                "volume_24h_usd": r.get("volume_24h_usd"), **(_money(r, rate) or {})}
    split = split_tokens(token_pool(top, bn, kc, team))
    sets = {lvl: {"picked": TOKEN_RISK_TEXT[lvl], "items": [coin(r) for r in split[lvl]]} for lvl in RISK_LEVELS}
    await events.track(db(), "nftgames_viewed", user_id=uid, props={"tab": "games"})
    return {"items": items, "game_tokens": {"plan_risk": me, "risk": risk, "picked": TOKEN_RISK_TEXT[risk],
                                            "items": sets[risk]["items"], "sets": sets},
            "usd_inr": round(rate, 2), "tips": GAME_TIPS, "as_of": iso(utcnow())}


@router.get("/nftgames/nfts")
async def nfts(user: dict = Depends(user_dep())):
    await plans.require(db(), user, FEATURE)
    rows = [c async for c in db().nft_collections.find({"status": {"$ne": "hidden"}}).sort("created_at", 1)]
    floors = await asyncio.gather(*[live_floor(c.get("me_symbol")) for c in rows])
    trend = await trending()
    units = {"SOL"} | {(c.get("floor_unit") or "SOL") for c in rows if c.get("floor")}
    rate, px = await asyncio.gather(_rate(), _prices(sorted(units)))
    sol_usd = (px.get("SOL") or {}).get("price_usd")
    sol_inr = sol_usd * rate if sol_usd else None
    items = []
    for c, f in zip(rows, floors):
        floor = _floor(c, f, px, rate)
        items.append(_withhold({**collection_public(c), "floor": floor, "rating": rate_collection(floor, sol_inr)}, c.get("xray")))
    for t in trend:
        t["floor_inr"] = smart_round(t["floor_sol"] * sol_usd * rate) if sol_usd else None
    await events.track(db(), "nftgames_viewed", user_id=str(user["_id"]), props={"tab": "nfts"})
    return {"items": items, "trending": trend, "magic_eden": magic_eden_mode(), "usd_inr": round(rate, 2),
            "tips": NFT_TIPS, "as_of": iso(utcnow())}


@router.post("/nftgames/games/{game_id}/steps/{step_id}")
async def tick(game_id: str, step_id: str, body: StepIn, user: dict = Depends(user_dep())):
    await plans.require(db(), user, FEATURE)
    g = await db().games.find_one({"_id": game_id, "status": {"$ne": "hidden"}})
    if not g or step_id not in {s["id"] for s in g.get("steps") or []}:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "Step not found."})
    uid = str(user["_id"])
    await db().game_progress.update_one({"_id": f"{uid}:{game_id}"},
                                        {("$addToSet" if body.done else "$pull"): {"done_steps": step_id},
                                         "$set": {"user_id": uid, "game_id": game_id}}, upsert=True)
    await events.track(db(), "game_step", user_id=uid, props={"game": game_id})
    p = await db().game_progress.find_one({"_id": f"{uid}:{game_id}"})
    rate, px = await asyncio.gather(_rate(), _prices([g.get("coin")]))
    return game_public(g, p.get("done_steps", []), _money(px.get((g.get("coin") or "").upper()), rate))


# ---------------------------------------------------------------- X-Ray on save ----
async def _xray(target: Optional[str]) -> Optional[dict]:
    if not target:
        return None
    from features.xray import run_xray
    try:
        x = await run_xray(target)
        return {"label": x["label"], "score": x["score"]}
    except Exception:  # noqa: BLE001 — an unreachable data source shouldn't block saving
        return None


async def _official(coin: Optional[str], link: Optional[str]) -> bool:
    """True when the link is the coin's own website on CoinGecko (pixels.xyz for PIXEL). Such a link is not put
    through the link X-Ray, which rightly distrusts endings like .xyz on sites it does not know."""
    if not coin or not link:
        return False
    from features.airdrop_auto import site
    try:
        info = await market.search(coin)
    except Exception:  # noqa: BLE001
        return False
    home = (info or {}).get("homepage") or ""
    return bool(home) and site(home) == site(link)


async def game_checks(coin: Optional[str], link: Optional[str]) -> dict:
    """The coin AND the site are checked; the card shows both, and `xray` is the riskier (a real coin behind a fake
    site is still a scam)."""
    verified = await _official(coin, link)
    x_coin = await _xray(coin)
    x_site = None if verified else await _xray(link)
    both = [x for x in (x_coin, x_site) if x]
    return {"link_verified": verified, "xray_coin": x_coin, "xray_site": x_site,
            "xray": max(both, key=lambda c: c["score"]) if both else None, "checked_at": utcnow()}


def _missing(what: str):
    return HTTPException(status_code=404, detail={"code": "not_found", "msg": f"{what} not found."})


async def save_game(body: GameIn, game_id: Optional[str] = None) -> dict:
    now = utcnow()
    old = await db().games.find_one({"_id": game_id}) if game_id else None
    if game_id and not old:
        raise _missing("Game")
    steps = reconcile_steps(body.steps, (old or {}).get("steps") or [])
    doc = {**body.model_dump(exclude={"steps"}), "steps": steps, "updated_at": now}
    doc["coin"] = (doc.get("coin") or "").strip().upper() or None
    doc.update(await game_checks(doc["coin"], doc.get("link")))
    if game_id:
        await db().games.update_one({"_id": game_id}, {"$set": doc})
        # Ticks on steps the team removed are dropped, so a later step can't inherit them.
        await db().game_progress.update_many({"game_id": game_id},
                                             {"$pull": {"done_steps": {"$nin": [s["id"] for s in steps]}}})
        return game_public(await db().games.find_one({"_id": game_id}))
    doc.update(_id=uuid.uuid4().hex[:12], created_at=now)
    await db().games.insert_one(doc)
    return game_public(doc)


async def save_collection(body: CollectionIn, collection_id: Optional[str] = None) -> dict:
    now = utcnow()
    if collection_id and not await db().nft_collections.find_one({"_id": collection_id}, {"_id": 1}):
        raise _missing("Collection")
    doc = {**body.model_dump(), "updated_at": now}
    if doc.get("floor") and not doc.get("floor_unit"):
        doc["floor_unit"] = "SOL"
    if doc.get("me_symbol") and not doc.get("link"):
        doc["link"] = ME_SITE + doc["me_symbol"]
    doc.update(xray=await _xray(doc.get("link")), checked_at=now)
    if collection_id:
        await db().nft_collections.update_one({"_id": collection_id}, {"$set": doc})
        return collection_public(await db().nft_collections.find_one({"_id": collection_id}))
    doc.update(_id=uuid.uuid4().hex[:12], created_at=now)
    await db().nft_collections.insert_one(doc)
    return collection_public(doc)


# ---------------------------------------------------------------- daily re-check ----
async def job_recheck(ctx) -> dict:
    """Daily: run Coin X-Ray again on every game (coin and site) and every collection link, so a coin that crashed or
    a site that changed hands does not keep an old "Looks safe". Nothing is hidden automatically; the team sees the
    labels in Admin › NFT & Games."""
    d, changed = ctx.db, []
    n_games = n_cols = 0
    async for g in d.games.find({}):
        n_games += 1
        new = await game_checks(g.get("coin"), g.get("link"))
        if (new["xray"] or {}).get("label") != (g.get("xray") or {}).get("label"):
            changed.append(f"{g['name']}: {(g.get('xray') or {}).get('label')} → {(new['xray'] or {}).get('label')}")
        await d.games.update_one({"_id": g["_id"]}, {"$set": new})
    async for c in d.nft_collections.find({}):
        n_cols += 1
        x = await _xray(c.get("link"))
        if (x or {}).get("label") != (c.get("xray") or {}).get("label"):
            changed.append(f"{c['name']}: {(c.get('xray') or {}).get('label')} → {(x or {}).get('label')}")
        await d.nft_collections.update_one({"_id": c["_id"]}, {"$set": {"xray": x, "checked_at": ctx.now}})
    return {"games": n_games, "collections": n_cols, "label_changes": changed[:20]}


# ---------------------------------------------------------------- starter list ----
# A first list so the screens are not empty: sample mode loads it, and Admin › NFT & Games has a button for it on a
# live server. Written from general knowledge of these projects, in careful words. The team should read every entry
# against the project's own site before members see it, and edit or delete freely.
STARTER_GAMES = [
    {"name": "Pixels", "chain": "Ronin", "genre": "Farming and exploring", "platforms": ["browser", "computer"],
     "start_cost": "free", "cost_note": "Free to start. Land NFTs and a VIP pass are optional extras.",
     "earn": "Farm, cook and finish tasks to earn in-game rewards. Some reward events pay in the PIXEL coin.",
     "coin": "PIXEL", "link": "https://www.pixels.xyz",
     "description": "A farming game you play in a web browser. It is the game shown in the workshop.",
     "risk_note": "Reward rules change often. Do not buy land or a pass before you have played the free version.",
     "steps": ["Open the official site and create a free account", "Finish the starting tasks on the free farm",
               "Make a new wallet only for games, then connect it", "Play for two weeks before you buy anything",
               "Run Coin X-Ray on PIXEL before you buy or hold the coin"]},
    {"name": "Axie Infinity", "chain": "Ronin", "genre": "Creature battles", "platforms": ["phone", "computer"],
     "start_cost": "free", "cost_note": "Free starter creatures to try. To earn fully you need creature NFTs.",
     "earn": "Win battles and finish seasons for in-game rewards. The game's coins are AXS and SLP.",
     "coin": "AXS", "link": "https://axieinfinity.com",
     "description": "One of the first play-to-earn games. You build a team of creatures and battle other players.",
     "risk_note": "Its coin fell more than 90% from its 2021 high when players left. Creature NFTs can lose value too.",
     "steps": ["Download the game from the official site only", "Play with the free starter creatures",
               "Make a new wallet only for games", "Learn how rewards work before you buy any creature NFT"]},
    {"name": "The Sandbox", "chain": "Ethereum", "genre": "Build and explore worlds", "platforms": ["computer"],
     "start_cost": "free", "cost_note": "Free to play the experiences. LAND NFTs and items cost money.",
     "earn": "Take part in seasons and events for rewards. Builders can sell items and experiences. The coin is SAND.",
     "coin": "SAND", "link": "https://www.sandbox.game",
     "description": "A virtual world where players build, own and play games on pieces of digital land.",
     "risk_note": "LAND prices fell a lot after 2022. Buy land only if you plan to build on it.",
     "steps": ["Create a free account on the official site", "Download the game and try a free experience",
               "Join a season only from inside the game or the official site", "Do not buy LAND in your first month"]},
    # 6 Dec 2026: five more for the live demo. Each coin and official site checked on CoinGecko that day; every one of
    # these coins was 99% or more below its all-time high, so each risk note says so.
    {"name": "Gods Unchained", "chain": "Immutable", "genre": "Card battles", "platforms": ["computer"],
     "start_cost": "free", "cost_note": "Free to play. You get a free starter deck. Buying card packs is optional.",
     "earn": "Win ranked games to earn rewards. Cards you own are NFTs you can trade. The coin is GODS.",
     "coin": "GODS", "link": "https://godsunchained.com",
     "description": "A trading card game, a bit like Hearthstone, from Immutable. One of the longest-running crypto games.",
     "risk_note": "The GODS coin is 99% below its all-time high. Card prices depend on how many people keep playing.",
     "steps": ["Open the official site yourself and create a free account", "Download the game and play the free tutorial",
               "Play ranked games with the free deck for a few weeks", "Make a new wallet only for games before you trade cards",
               "Run Coin X-Ray on GODS before you buy or hold the coin"]},
    {"name": "Illuvium", "chain": "Ethereum", "genre": "Creature collecting and battles", "platforms": ["computer"],
     "start_cost": "free", "cost_note": "Free to download and play. Creatures and items as NFTs cost money.",
     "earn": "Explore, catch creatures and win battles. Some events give rewards. The coin is ILV.",
     "coin": "ILV", "link": "https://illuvium.io",
     "description": "A 3D game where you explore, capture creatures called Illuvials and battle with them. Runs on a computer.",
     "risk_note": "The ILV coin is more than 99% below its all-time high. Parts of the game are still being built.",
     "steps": ["Open the official site yourself and download the game", "Play the free parts first",
               "Make a new wallet only for games", "Do not buy creatures or land in your first month",
               "Run Coin X-Ray on ILV before you buy or hold the coin"]},
    {"name": "Big Time", "chain": "Ethereum", "genre": "Action role-playing", "platforms": ["computer"],
     "start_cost": "free", "cost_note": "Free to play. Some items and spaces in the game cost money.",
     "earn": "Play dungeons with friends. Rare items and the BIGTIME coin can drop as you play.",
     "coin": "BIGTIME", "link": "https://bigtime.gg",
     "description": "A multiplayer action game where groups of players fight through time-travel dungeons on a computer.",
     "risk_note": "The BIGTIME coin is more than 99% below its all-time high. Drops are rare and their value changes.",
     "steps": ["Open the official site yourself and create a free account", "Download the game and play free",
               "Make a new wallet only for games before you link one", "Play for a few weeks before you buy anything",
               "Run Coin X-Ray on BIGTIME before you buy or hold the coin"]},
    {"name": "Decentraland", "chain": "Ethereum", "genre": "Virtual world", "platforms": ["computer", "browser"],
     "start_cost": "free", "cost_note": "Free to explore, even as a guest. LAND, names and wearables cost money.",
     "earn": "Join events and quests that sometimes give free wearables. Builders can sell items. The coin is MANA.",
     "coin": "MANA", "link": "https://decentraland.org",
     "description": "One of the first virtual worlds on a blockchain, owned in part by its users. Has concerts, games and events.",
     "risk_note": "The MANA coin is 99% below its all-time high, and LAND prices fell a lot. Visit free before you buy.",
     "steps": ["Open the official site yourself and enter as a guest", "Visit a few events and places for free",
               "Make a new wallet only for games before you claim items", "Do not buy LAND or names in your first month",
               "Run Coin X-Ray on MANA before you buy or hold the coin"]},
    {"name": "Splinterlands", "chain": "Hive", "genre": "Card battles", "platforms": ["browser", "phone"],
     "start_cost": "free", "cost_note": "Free to try. To earn rewards you usually need to buy cards or a pass first.",
     "earn": "Win card battles and finish quests to earn reward cards and the SPS coin.",
     "coin": "SPS", "link": "https://splinterlands.com",
     "description": "A card battle game in the web browser and on phones, running since 2018. Battles take about a minute.",
     "risk_note": "The SPS coin is more than 99% below its all-time high. Do not spend money just to chase rewards.",
     "steps": ["Open the official site yourself and create a free account", "Play the free battles to learn the game",
               "Read how rewards work before you buy cards or a pass", "Spend only an amount you would spend on a normal game",
               "Run Coin X-Ray on SPS before you buy or hold the coin"]},
]
STARTER_COLLECTIONS = [
    {"name": "Mad Lads", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "mad_lads",
     "holders_get": "Access to the Backpack community. Holders have received token airdrops in the past. Nothing is promised for the future.",
     "risk_note": "The price moves a lot and can halve within weeks. Check today's floor before you decide anything.",
     "description": "A well-known Solana collection from the team behind the Backpack wallet and exchange."},
    {"name": "Solana Monkey Business", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "solana_monkey_business",
     "holders_get": "Membership of MonkeDAO, one of the oldest Solana communities, run by its holders.",
     "risk_note": "An old collection with few buyers on some days. It can take time to sell.",
     "description": "One of the first big NFT collections on Solana."},
    {"name": "Claynosaurz", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "claynosaurz",
     "holders_get": "Access to the brand's community, events and drops. Nothing is promised.",
     "risk_note": "Its value depends on the brand growing outside crypto. That may not happen.",
     "description": "Clay-style dinosaur characters from a team of animation artists."},
    {"name": "Pixels Farm Land", "chain": "Ronin", "marketplace": "opensea", "link": "https://opensea.io/collection/pixels-farm",
     "holders_get": "A farm inside the Pixels game. The owner keeps what they grow and gets a share of what other players grow on it.",
     "risk_note": "Worth something only while people play Pixels. If players leave, the land price falls with them.",
     "description": "The land NFTs of the Pixels game. Deepak shows this collection in the workshop."},
    # 6 Dec 2026: six more for the live demo. The Solana ones had live floors and trades on Magic Eden that day.
    {"name": "Okay Bears", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "okay_bears",
     "holders_get": "Membership of the Okay Bears community and its events. Nothing is promised.",
     "risk_note": "Its floor was many times higher in 2022. Prices can keep falling.",
     "description": "10,000 bear pictures on Solana. One of the best-known Solana collections from 2022."},
    {"name": "Famous Fox Federation", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "famous_fox_federation",
     "holders_get": "Access to the fox community and tools made for Solana NFT traders. Nothing is promised.",
     "risk_note": "Value depends on the team staying active. Few buyers some days, so it can take time to sell.",
     "description": "Fox pictures on Solana from a team known for building tools for NFT traders."},
    {"name": "DeGods", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "degods",
     "holders_get": "Membership of the DeGods community. Holders have received airdrops in the past. Nothing is promised.",
     "risk_note": "DeGods has moved between blockchains before. Check that you are buying the Solana one shown here.",
     "description": "One of the most famous Solana collections, sister to y00ts."},
    {"name": "y00ts", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "y00ts",
     "holders_get": "Membership of the y00ts community. Nothing is promised.",
     "risk_note": "y00ts has moved between blockchains before. Check that you are buying the Solana one shown here.",
     "description": "Cartoon characters from the team behind DeGods."},
    {"name": "Solana Monkey Business Gen3", "chain": "Solana", "marketplace": "magiceden", "me_symbol": "smb_gen3",
     "holders_get": "Membership of MonkeDAO, the community run by Solana Monkey Business holders.",
     "risk_note": "A newer generation of the monkeys. It may never be worth what the older ones are.",
     "description": "The third generation of Solana Monkey Business, one of the first big Solana collections."},
    {"name": "Pudgy Penguins", "chain": "Ethereum", "marketplace": "opensea", "link": "https://opensea.io/collection/pudgypenguins",
     "holders_get": "Membership of the Pudgy Penguins community. The brand sells toys in shops and has its own coin, PENGU.",
     "risk_note": "Usually far pricier than the Solana collections here. Check today's floor on OpenSea before deciding anything.",
     "description": "8,888 penguin pictures on Ethereum that grew into a toy and cartoon brand sold in real shops."},
]


async def load_starter(only: Optional[str] = None) -> dict:
    """Fill an EMPTY games list and an EMPTY collections list from the starter entries. A list with anything in it
    is left alone, so nothing the team wrote is touched or doubled."""
    d = db()
    out = {"games": 0, "collections": 0}
    if only in (None, "games") and not await d.games.count_documents({}):
        for g in STARTER_GAMES:
            await save_game(GameIn(**{**g, "steps": [{"text": t} for t in g["steps"]]}))
            out["games"] += 1
    if only in (None, "collections") and not await d.nft_collections.count_documents({}):
        for c in STARTER_COLLECTIONS:
            await save_collection(CollectionIn(**c))
            out["collections"] += 1
    return out
