"""Crypto Verdicts: daily AI committee on the top 10 coins, Forecast, Debate, Market Pulse with the
Bitcoin Cycle Meter, watchlist alerts and Monday Picks.

verdicts {_id: "<date>:<SYM>", date, symbol, name, verdict, confidence, summary, bull, bear, chair,
          price_usd, indicators, changed_from, created_at}
watchlists {_id: uid, symbols}
picks {_id: week_of (YYYY-MM-DD Monday), published, picks: [{symbol, name, verdict, confidence, reasoning, price_at_pick_usd}]}
etf_flows {_id: date, date, net_usd_m, note}
"""
from __future__ import annotations

import asyncio
import math
import re
import statistics
import time
from dataclasses import dataclass
from datetime import date, timedelta, timezone
from typing import Literal, Optional

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

import llm
import market
import plans
from auth import optional_user
from core.deps import user_dep
from core.flags import is_on
from core.vendors import vendor_mode
from crypto.fx import usd_inr
from features import DISCLAIMER
from growth import events

log = logging.getLogger("verdicts")
from growth.clock import IST, utcnow
from notify.service import alert
from state import db
from util import iso, r2, smart_round

router = APIRouter(tags=["verdicts"])

HALVINGS = [date(2012, 11, 28), date(2016, 7, 9), date(2020, 5, 11), date(2024, 4, 20)]
NEXT_HALVING_EST = date(2028, 4, 15)


def today_ist() -> str:
    return utcnow().astimezone(IST).date().isoformat()


# ------------------------------------------------------------------ indicators ----
def ema(vals: list[float], n: int) -> float:
    k = 2 / (n + 1)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def rsi(vals: list[float], n: int = 14) -> float:
    gains, losses = [], []
    for a, b in zip(vals[-n - 1:-1], vals[-n:]):
        d = b - a
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
    g, l = sum(gains) / n, sum(losses) / n
    return 100.0 if l == 0 else round(100 - 100 / (1 + g / l), 1)


def indicators(closes: list[float]) -> dict:
    last = closes[-1]
    rets = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
    vol = statistics.pstdev(rets[-30:]) if len(rets) >= 30 else (statistics.pstdev(rets) if len(rets) > 1 else 0.03)
    hi90 = max(closes[-90:])
    return {"price": last, "rsi14": rsi(closes), "ema20": ema(closes[-60:], 20), "ema50": ema(closes[-120:], 50),
            "chg7": round((last / closes[-8] - 1) * 100, 1) if len(closes) > 8 else 0.0,
            "chg30": round((last / closes[-31] - 1) * 100, 1) if len(closes) > 31 else 0.0,
            "vol30_ann": round(vol * math.sqrt(365) * 100, 1), "drawdown90": round((last / hi90 - 1) * 100, 1),
            "daily_vol": vol, "drift": statistics.fmean(rets[-90:]) if rets else 0.0}


@dataclass(frozen=True)
class Signal:
    """One rule-based argument: the plain-English point and the number that backs it.

    Points and evidence are created together, so a point can never be paired with
    another point's data (QA 3 Nov: the fake debate zipped two fixed lists by position)."""
    point: str
    evidence: str

    def as_dict(self) -> dict:
        return {"point": self.point, "evidence": self.evidence}


# Always-true context used to fill a side to 3 points when the indicators give fewer.
_BULL_FILLERS = (
    Signal("One of the largest coins by market value, so it trades a lot every day.", "Rank #{rank} by market size"),
    Signal("Steady buyers through past cycles have been rewarded over the long run.", "Past 4-year cycles"),
    Signal("Regular monthly buying smooths out the jumps.", "Rupee-cost averaging"),
)
_BEAR_FILLERS = (
    Signal("Crypto can fall 30–50% even in good years.", "Yearly volatility {vol30_ann}%"),
    Signal("News and big-holder selling can move the price fast.", "Unregulated market"),
    Signal("There is no investor protection if an exchange fails.", "Crypto is unregulated in India"),
)


# ------------------------------------------------------------------ plain words ----
# The audience is webinar beginners: no indicator names (RSI, EMA …) and no raw indicator values in anything they
# read. The AI is given the data already in plain words and told to keep it that way; plain_words() cleans up any
# reply (or stored verdict) that slips anyway. (QA 10 Nov: 48 reasons said "EMA20 (594.9)" or "RSI is 39.9".)
PLAIN_RULES = ("Write for beginners who have never read a trading chart. Never name technical indicators (no RSI, EMA, "
               "SMA, MACD or similar) and never quote their values; say '20-day average price', '50-day average price' "
               "or 'momentum' in plain words instead. Write every price in US dollars with a $ sign, e.g. $553.80.")


def usd(p: Optional[float]) -> str:
    if p is None:
        return "—"
    p = float(p)
    return f"${p:,.2f}" if abs(p) >= 1 else f"${p:.4g}"


def momentum_word(r: float) -> str:
    """Same bands as signals(): over 72 overheated, under 30 oversold, 50 the middle."""
    return ("overheated" if r > 72 else "very weak" if r < 30 else "positive" if r >= 50 else "weak")


def trend_gap(ind: dict) -> float:
    return (ind["ema20"] / ind["ema50"] - 1) * 100 if ind.get("ema50") else 0.0


def trend_evidence(ind: dict) -> str:
    g = trend_gap(ind)
    return f"20-day average {abs(g):.1f}% {'above' if g >= 0 else 'below'} the 50-day"


def plain_facts(ind: dict) -> str:
    """The indicator data in the words the reader should see."""
    g = trend_gap(ind)
    dd = ind["drawdown90"]
    high = "at its 90-day high" if dd >= 0 else f"{abs(dd)}% below its 90-day high"
    return (f"price {usd(ind['price'])}; 20-day average price is {abs(g):.1f}% {'above' if g >= 0 else 'below'} the "
            f"50-day average price (short-term trend {'up' if g >= 0 else 'down'}); recent momentum is "
            f"{momentum_word(ind['rsi14'])}; 7-day change "
            f"{ind['chg7']}%; 30-day change {ind['chg30']}%; yearly volatility {ind['vol30_ann']}%; {high}")


_NUM = r"\d[\d,]*(?:\.\d+)?"
_PAREN_NUM = re.compile(r"\s*\(\s*\$?" + _NUM + r"\s*\)")
_AVG = re.compile(r"\b(?:the\s+)?(?:EMA|SMA|MA)\s?-?(\d+)\b(?:\s+average)?", re.I)
_AVG_TAIL = re.compile(r"\b(?:the\s+)?(\d+)-day\s+(?:EMA|SMA|MA|moving average)\b", re.I)
_RSI_VAL = re.compile(r"\b(?:(?:an?|the|its)\s+)?(?:\d+-day\s+)?RSI(?:\s?\(?14\)?)?\s*(?:reading\s+)?(?:is|of|at|=|:|near|around|reads)?"
                      r"\s*(?:around\s+|about\s+|near\s+|at\s+)?(\d+(?:\.\d+)?)\b", re.I)
_RSI = re.compile(r"\b(?:the\s+|its\s+)?(?:\d+-day\s+)?RSI(?:\s?\(?14\)?)?\b", re.I)
_BARE_PRICE = re.compile(r"\b(price(?:\s+(?:of|is|at|near|around))?\s+)(" + _NUM + r")(?!\d|[.,]\d|\s*%)", re.I)


def plain_words(text):
    """Swap indicator jargon for plain words and give bare prices a $ sign. Leaves anything else untouched."""
    if not isinstance(text, str) or not text:
        return text
    t = _PAREN_NUM.sub("", text) if re.search(r"EMA|SMA|\bMA\d|average", text, re.I) else text
    t = _AVG.sub(lambda m: f"the {m.group(1)}-day average", t)
    t = _AVG_TAIL.sub(lambda m: f"the {m.group(1)}-day average", t)
    t = _RSI_VAL.sub(lambda m: f"{momentum_word(float(m.group(1)))} momentum", t)
    t = _RSI.sub("momentum", t)
    t = _BARE_PRICE.sub(lambda m: m.group(1) + "$" + m.group(2), t)
    t = re.sub(r"\bthe the\b", "the", t)
    return t[:1].upper() + t[1:]


def plain_list(items):
    if not isinstance(items, list):
        return items
    return [({**i, **{k: plain_words(i.get(k)) for k in ("point", "evidence") if k in i}} if isinstance(i, dict)
             else plain_words(i)) for i in items]


def signals(ind: dict, rank: Optional[int] = None) -> tuple[int, list[Signal], list[Signal]]:
    """Score (−4…+3) plus bull and bear signals (3 each, most specific first)."""
    s = 0
    bull: list[Signal] = []
    bear: list[Signal] = []
    trend_ev = trend_evidence(ind)
    if ind["ema20"] > ind["ema50"]:
        s += 1
        bull.append(Signal("Short-term trend is above the longer trend (20-day average over 50-day).", trend_ev))
    else:
        s -= 1
        bear.append(Signal("Short-term trend is below the longer trend (20-day average under 50-day).", trend_ev))
    chg_ev = f"30-day change {ind['chg30']}%"
    if ind["chg30"] > 5:
        s += 1
        bull.append(Signal(f"Up {ind['chg30']}% over 30 days — buyers are in control.", chg_ev))
    elif ind["chg30"] < -5:
        s -= 1
        bear.append(Signal(f"Down {abs(ind['chg30'])}% over 30 days — sellers are in control.", chg_ev))
    r = ind["rsi14"]
    mom_ev = f"14-day momentum: {momentum_word(r)}"
    if r > 72:
        s -= 1
        bear.append(Signal("Momentum is overheated after a fast rise — pullbacks are common from here.", mom_ev))
    elif r < 30:
        s += 1
        bull.append(Signal("Momentum is very weak after a fast fall — bounces often start near here.", mom_ev))
    elif r >= 50:
        bull.append(Signal("Momentum is positive but not extreme.", mom_ev))
    else:
        bear.append(Signal("Momentum is weak but not extreme.", mom_ev))
    dd_ev = f"{ind['drawdown90']}% from the 90-day high"
    if ind["drawdown90"] < -25:
        bear.append(Signal(f"{abs(ind['drawdown90'])}% below its 90-day high.", dd_ev))
        bull.append(Signal("A deep fall can mean better long-term entry prices for steady buyers.", dd_ev))
    if ind["vol30_ann"] > 90:
        bear.append(Signal(f"Very jumpy: about {ind['vol30_ann']:.0f}% yearly volatility.", f"Yearly volatility {ind['vol30_ann']}%"))
    ctx = {"rank": rank or "—", "vol30_ann": ind["vol30_ann"]}
    for side, fillers in ((bull, _BULL_FILLERS), (bear, _BEAR_FILLERS)):
        for f in fillers:
            if len(side) >= 3:
                break
            side.append(Signal(f.point, f.evidence.format(**ctx)))
    return s, bull[:3], bear[:3]


def rule_verdict(ind: dict, rank: Optional[int] = None) -> tuple[str, int, list[Signal], list[Signal]]:
    s, bull, bear = signals(ind, rank)
    verdict = "Bullish" if s >= 2 else "Bearish" if s <= -2 else "Neutral"
    conf = min(85, 50 + abs(s) * 9)
    return verdict, conf, bull, bear


# ------------------------------------------------------------------ daily job ----
async def committee(sym: str, name: str, ind: dict) -> dict:
    v, conf, bull_s, bear_s = rule_verdict(ind)
    bull, bear = [x.point for x in bull_s], [x.point for x in bear_s]

    def fake():
        return {"bull": bull, "bear": bear, "verdict": v, "confidence": conf,
                "summary": {"Bullish": f"{name} looks strong for now; buyers have the edge.",
                            "Bearish": f"{name} is weak for now; let it settle before adding.",
                            "Neutral": f"{name} is undecided; no strong edge either way."}[v],
                "chair": f"{v} with {conf}% confidence. {bull[0] if v != 'Bearish' else bear[0]}"}
    sys = ("You are a crypto research committee for Indian beginners: a bull analyst, a bear analyst and a chair. "
           "Use only the data given. Plain English, short sentences, no price targets, no 'buy'/'sell' instructions. "
           + PLAIN_RULES)
    prompt = (f"Coin: {name} ({sym}). Data: {plain_facts(ind)}.\nReturn {{\"bull\": [3 short points], \"bear\": [3 short points], "
              '"verdict": "Bullish|Neutral|Bearish", "confidence": 0-100, "summary": one line, "chair": two sentences}.')
    # made_by: "ai" when the model's answer is used, "rules" when the backup wording is (no key, AI error, bad reply),
    # so the page never calls a rule-made verdict an AI committee's (QA 10 Nov).
    try:
        out = await llm.complete_json(task="committee", system=sys, prompt=prompt, fake=fake, model="strong")
        made_by = "rules" if llm.mode() == "fake" else "ai"
        if out.get("verdict") not in ("Bullish", "Neutral", "Bearish"):
            out, made_by = fake(), "rules"
    except llm.LLMError:
        out, made_by = fake(), "rules"
    out = {**out, "bull": plain_list(out.get("bull") or []), "bear": plain_list(out.get("bear") or []),
           "summary": plain_words(out.get("summary")), "chair": plain_words(out.get("chair"))}
    return {**out, "made_by": made_by}


async def job_daily(ctx) -> dict:
    if not is_on("CRYPTO_COMMITTEE"):
        return {"status": "off"}
    d = ctx.db
    day = ctx.now.astimezone(IST).date().isoformat()
    coins = await market.top_coins(10)
    # The start price for hit-rate scoring comes from the same price source the scoring job reads later
    # (Twelve Data when configured), not from the market-cap list.
    live = await market.prices([c["symbol"] for c in coins]) if coins else {}
    done = changed = 0
    for c in coins:
        sym = c["symbol"]
        hist = await market.history(sym, 150)
        closes = [p for _, p in hist]
        if len(closes) < 60:
            continue
        ind = indicators(closes)
        out = await committee(sym, c["name"], ind)
        prev = await d.verdicts.find_one({"symbol": sym, "date": {"$lt": day}}, sort=[("date", -1)])
        changed_from = prev["verdict"] if prev and prev["verdict"] != out["verdict"] else None
        doc = {"_id": f"{day}:{sym}", "date": day, "symbol": sym, "name": c["name"], "rank": c.get("rank"),
               "verdict": out["verdict"], "confidence": int(out.get("confidence") or 50),
               "summary": out.get("summary"), "bull": out.get("bull", [])[:3], "bear": out.get("bear", [])[:3],
               "chair": out.get("chair"),
               "price_usd": (live.get(sym) or {}).get("price_usd") or c.get("price_usd"),
               "price_source": (live.get(sym) or {}).get("source") or market.price_source(),
               "indicators": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in ind.items()},
               "changed_from": changed_from, "made_by": out.get("made_by", "rules"), "created_at": ctx.now}
        await d.verdicts.replace_one({"_id": doc["_id"]}, doc, upsert=True)
        done += 1
        if changed_from:
            changed += 1
            from notify.service import alert_many   # bulk: thousands of watchers per coin at 05:30
            watchers = [w["_id"] async for w in d.watchlists.find({"symbols": sym}, {"_id": 1})]
            await alert_many(d, watchers, "verdict_changed", f"{sym} verdict changed: {changed_from} → {out['verdict']}",
                             out.get("summary") or "", link=f"/app/coin/{sym}", dedupe=f"vc:{day}:{sym}")
    # A coin that dropped out of the list keeps its earlier entry for the same day; remove it so a re-run
    # ("Run now") replaces the whole list (QA 10 Nov: FIGR_HELOC stayed after the filter changed).
    if done:
        rated = [c["symbol"] for c in coins]
        await d.verdicts.delete_many({"date": day, "symbol": {"$nin": rated}, "backtest": {"$ne": True}})
    return {"coins": done, "changed": changed, "date": day}


async def latest_date(d) -> Optional[str]:
    row = await d.verdicts.find_one({}, sort=[("date", -1)])
    return row["date"] if row else None


def shape(v: dict, details: bool, live: Optional[dict] = None, watched: bool = False) -> dict:
    out = {"symbol": v["symbol"], "name": v.get("name"),
           "price_usd": smart_round((live or {}).get("price_usd") or v.get("price_usd")),
           "change_24h": r2((live or {}).get("change_24h")), "verdict": v["verdict"], "confidence": v["confidence"],
           "changed_from": v.get("changed_from"), "summary": plain_words(v.get("summary")), "watched": watched, "date": v["date"],
           "bull": None, "bear": None, "chair": None, "made_by": v.get("made_by", "rules")}
    if details:
        out.update(bull=plain_list(v.get("bull")), bear=plain_list(v.get("bear")), chair=plain_words(v.get("chair")))
    return out


async def latest_verdict(d, symbol: str, details: bool = False) -> Optional[dict]:
    v = await d.verdicts.find_one({"symbol": symbol.upper()}, sort=[("date", -1)])
    return shape(v, details) if v else None


async def _plan_of(request: Request) -> tuple[Optional[dict], str]:
    user = await optional_user(request)
    if not user:
        return None, "free"
    return user, (await plans.effective_plan(db(), user))["plan"]


async def _watched(user: Optional[dict]) -> set[str]:
    if not user:
        return set()
    w = await db().watchlists.find_one({"_id": str(user["_id"])})
    return set((w or {}).get("symbols") or [])


@router.get("/verdicts/today")
async def today(request: Request):
    user, plan = await _plan_of(request)
    day = await latest_date(db())
    if not day:
        return {"date": None, "updated_at": None, "coins": [], "disclaimer": DISCLAIMER}
    rows = [v async for v in db().verdicts.find({"date": day}).sort("rank", 1)]
    live = await market.prices([v["symbol"] for v in rows])
    watched = await _watched(user)
    details = plans.plan_allows(plan, "verdict_details")
    if user:
        await events.track(db(), "verdicts_viewed", user_id=str(user["_id"]))
    return {"date": day, "updated_at": iso(max(v["created_at"] for v in rows)) if rows else None,
            "coins": [shape(v, details, live.get(v["symbol"]), v["symbol"] in watched) for v in rows],
            "disclaimer": DISCLAIMER}


@router.get("/verdicts/coin/{symbol}")
async def coin(symbol: str, request: Request):
    user, plan = await _plan_of(request)
    sym = symbol.upper()[:15]
    info = await market.search(sym)
    if not info:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": f"We couldn't find {sym}."})
    v = await db().verdicts.find_one({"symbol": sym}, sort=[("date", -1)])
    details = plans.plan_allows(plan, "verdict_details")
    hist = [{"date": h["date"], "verdict": h["verdict"], "confidence": h["confidence"]}
            async for h in db().verdicts.find({"symbol": sym}).sort("date", -1).limit(30)]
    return {"coin": {"symbol": info.get("symbol"), "name": info.get("name"), "rank": info.get("rank"),
                     "price_usd": smart_round(info.get("price_usd")), "change_24h": r2(info.get("change_24h")),
                     "market_cap_usd": info.get("market_cap_usd"), "ath_usd": smart_round(info.get("ath_usd")),
                     "description": info.get("description")},
            "verdict": shape(v, details, info, sym in await _watched(user)) if v else None,
            "history": hist, "disclaimer": DISCLAIMER}


# ------------------------------------------------------------------ forecast ----
class ForecastIn(BaseModel):
    symbol: str = Field(..., max_length=15)
    horizon_days: Literal[7, 30] = 7


async def _kronos(sym: str, hist: list[tuple[str, float]], horizon: int) -> Optional[list[float]]:
    import os
    if vendor_mode("kronos") != "live":
        return None
    bars = [{"timestamp": d + "T00:00:00Z", "open": p, "high": p, "low": p, "close": p, "volume": 0} for d, p in hist[-400:]]
    try:
        async with httpx.AsyncClient(timeout=85) as c:
            r = await c.post(os.environ["KRONOS_API_URL"], headers={"x-api-key": os.environ["KRONOS_API_KEY"]},
                             json={"symbol": f"{sym}-USD", "history": bars, "pred_len": horizon, "samples": 6})
            r.raise_for_status()
            path = r.json().get("expected_path")
            return [float(x) for x in path][:horizon] if path else None
    except Exception:  # noqa: BLE001 — fall back to the statistical band
        return None


def statistical_path(last: float, drift: float, vol: float, horizon: int, kronos: Optional[list[float]] = None) -> list[dict]:
    mu = max(-0.004, min(0.004, drift * 0.5))     # shrink the trend: crypto momentum fades
    out = []
    for t in range(1, horizon + 1):
        mid = kronos[t - 1] if kronos and len(kronos) >= t else last * math.exp(mu * t)
        band = 1.2816 * vol * math.sqrt(t)          # 80% range
        out.append({"day": t, "price_usd": smart_round(mid), "low_usd": smart_round(mid * math.exp(-band)),
                    "high_usd": smart_round(mid * math.exp(band))})
    return out


# CoinGecko's free and demo keys serve only the last 365 days of prices: 400 was answered 401, and every forecast
# failed with a server error (found 6 Dec 2026, before the Day 3 demo). 365 days is plenty for the trend and swings.
FORECAST_HISTORY_DAYS = 365


async def forecast_for(sym: str, horizon: int) -> dict:
    try:
        hist = await market.history(sym, FORECAST_HISTORY_DAYS)
    except Exception as e:  # noqa: BLE001 — a price source that fails must give a clear message, not a server error
        log.warning("forecast history %s failed: %s", sym, e)
        raise HTTPException(status_code=503, detail={"code": "prices_unavailable",
                                                     "msg": "Prices could not be loaded just now. Try again in a minute."})
    if len(hist) < 60:
        raise HTTPException(status_code=404, detail={"code": "no_history", "msg": f"Not enough price history for {sym}."})
    closes = [p for _, p in hist]
    ind = indicators(closes)
    live = (await market.prices([sym])).get(sym, {})
    last = live.get("price_usd") or closes[-1]
    kr = await _kronos(sym, hist, horizon)
    path = statistical_path(last, ind["drift"], ind["daily_vol"], horizon, kr)
    end = path[-1]
    return {"symbol": sym, "horizon_days": horizon, "last_price_usd": smart_round(last),
            "expected_price_usd": end["price_usd"], "low_usd": end["low_usd"], "high_usd": end["high_usd"],
            "expected_move_pct": round((end["price_usd"] / last - 1) * 100, 1), "path": path,
            "model": "kronos" if kr else "statistical", "as_of": iso(utcnow()),
            "disclaimer": "A model's range for where the price may land (80% of outcomes), not a target. " + DISCLAIMER}


@router.post("/verdicts/forecast")
async def forecast(body: ForecastIn, user: dict = Depends(user_dep())):
    plan = await plans.require(db(), user, "forecast")
    usage = await plans.consume(db(), user, "forecast", plan)
    try:
        out = await forecast_for(body.symbol.upper(), body.horizon_days)
    except Exception:
        await plans.refund(db(), user, "forecast")          # a forecast that failed doesn't count against the plan
        raise
    await events.track(db(), "forecast_run", user_id=str(user["_id"]), props={"symbol": body.symbol.upper(), "horizon": body.horizon_days})
    return {**out, "usage": usage}


# ------------------------------------------------------------------ debate ----
class DebateIn(BaseModel):
    symbol: str = Field(..., max_length=15)


def _valid_debate(out) -> Optional[dict]:
    """A model reply is used only if both sides have 3 {point, evidence} strings and the chair verdict is known;
    anything else falls back to the rule-based debate rather than showing a lopsided or half-empty screen."""
    if not isinstance(out, dict):
        return None
    for side in ("bull", "bear"):
        items = out.get(side)
        if not isinstance(items, list) or len(items) < 3:
            return None
        if not all(isinstance(i, dict) and str(i.get("point") or "").strip() and str(i.get("evidence") or "").strip()
                   for i in items[:3]):
            return None
    chair = out.get("chair")
    if not isinstance(chair, dict) or chair.get("verdict") not in ("Bullish", "Neutral", "Bearish"):
        return None
    return out


# Day 3 (6 Dec) stress test: slide 32 has every member run a Debate in the same two minutes, and each one was a
# fresh call to the strong model (15–25 s). Every member gets the same debate for a coin on a given day, so it is
# shared: the first request for a coin calls the AI, members asking at the same moment wait for that one call, and
# later ones get it at once. An AI debate is kept 2 hours; the rules fallback (AI busy or down) only 5 minutes.
DEBATE_TTL_S, DEBATE_RULES_TTL_S = 2 * 3600, 300
_debates: dict[str, tuple[float, dict]] = {}
_debating: dict[str, asyncio.Future] = {}


def reset_debates() -> None:
    _debates.clear()
    _debating.clear()


async def shared_debate(sym: str) -> dict:
    hit = _debates.get(sym)
    if hit and time.time() - hit[0] < (DEBATE_TTL_S if hit[1].get("made_by") == "ai" else DEBATE_RULES_TTL_S):
        return hit[1]
    fut = _debating.get(sym)
    if fut is None:
        fut = asyncio.ensure_future(debate_for(sym))
        _debating[sym] = fut

        def _done(f, s=sym):
            _debating.pop(s, None)
            if not f.cancelled() and f.exception() is None:
                _debates[s] = (time.time(), f.result())
        fut.add_done_callback(_done)
    return await asyncio.shield(fut)


async def debate_for(sym: str) -> dict:
    try:
        hist = await market.history(sym, 150)
    except Exception as e:  # noqa: BLE001 — a price source that fails must give a clear message, not a server error
        log.warning("debate history %s failed: %s", sym, e)
        raise HTTPException(status_code=503, detail={"code": "prices_unavailable",
                                                     "msg": "Prices could not be loaded just now. Try again in a minute."})
    if len(hist) < 60:
        raise HTTPException(status_code=404, detail={"code": "no_history", "msg": f"Not enough price history for {sym}."})
    info = await market.search(sym) or {"name": sym}
    ind = indicators([p for _, p in hist])
    v, conf, bull, bear = rule_verdict(ind, info.get("rank"))

    def fake():
        return {"bull": [x.as_dict() for x in bull], "bear": [x.as_dict() for x in bear],
                "chair": {"verdict": v, "confidence": conf,
                          "call": f"On balance {v.lower()}. {'The trend supports buyers' if v == 'Bullish' else 'Wait for the trend to improve' if v == 'Bearish' else 'Neither side has a clear edge'}; size any buy so a 40% fall wouldn't hurt."}}
    sys = ("Run a debate on one crypto coin for Indian beginners: bull analyst (3 points), bear analyst (3 points), then a chair "
           "who weighs both. Each point has short evidence from the data. Plain English. No price targets, no instructions to buy or sell. "
           + PLAIN_RULES)
    prompt = (f"{info.get('name')} ({sym}). Data: {plain_facts(ind)}; market cap rank {info.get('rank')}.\n"
              'Return {"bull": [{"point", "evidence"}], "bear": [{"point", "evidence"}], "chair": {"verdict": "Bullish|Neutral|Bearish", "confidence": 0-100, "call": str}}.')
    made_by = "rules"
    try:
        got = _valid_debate(await llm.complete_json(task="debate", system=sys, prompt=prompt, fake=fake, model="strong",
                                                    max_tokens=4000))
        out, made_by = (got, "ai" if llm.mode() != "fake" else "rules") if got else (fake(), "rules")
    except llm.LLMError:
        out = fake()
    chair = out.get("chair")
    if isinstance(chair, dict):
        chair = {**chair, "call": plain_words(chair.get("call"))}
    return {"symbol": sym, "bull": plain_list(out.get("bull", [])[:3]), "bear": plain_list(out.get("bear", [])[:3]),
            "chair": chair,
            "made_by": made_by, "as_of": iso(utcnow()), "disclaimer": DISCLAIMER}


@router.post("/verdicts/debate")
async def debate(body: DebateIn, user: dict = Depends(user_dep())):
    plan = await plans.require(db(), user, "debate")
    usage = await plans.consume(db(), user, "debate", plan)
    try:
        out = await shared_debate(body.symbol.upper())
    except Exception:
        await plans.refund(db(), user, "debate")            # a debate that failed doesn't count against the plan
        raise
    await events.track(db(), "debate_run", user_id=str(user["_id"]), props={"symbol": body.symbol.upper()})
    return {**out, "usage": usage}


# ------------------------------------------------------------------ pulse ----
def cycle(today: date, btc_price: Optional[float], ath: Optional[float]) -> dict:
    last = max(h for h in HALVINGS if h <= today)
    since = (today - last).days
    span = (NEXT_HALVING_EST - last).days
    months = since / 30.44
    if months < 6:
        phase, note = "Post-halving build-up", "In past cycles prices often moved sideways for months after the halving."
    elif months < 18:
        phase, note = "Expansion", "In past cycles this was the strongest stretch — and where the cycle top formed."
    elif months < 30:
        phase, note = "Late cycle", "In past cycles the top came around 12–18 months after the halving; big falls followed."
    else:
        phase, note = "Cool-off & accumulation", ("In past cycles this stretch had the deepest falls and the best long-term "
                                                   "entry prices for steady buyers.")
    dd = round((btc_price / ath - 1) * 100, 1) if btc_price and ath else None
    return {"last_halving": last.isoformat(), "next_halving_est": NEXT_HALVING_EST.strftime("%Y-%m"),
            "days_since": since, "days_to_next": (NEXT_HALVING_EST - today).days, "phase": phase,
            "phase_note": note + " Past cycles don't guarantee the next one.", "ath_usd": smart_round(ath),
            "drawdown_from_ath_pct": dd, "position_pct": round(min(100.0, since / span * 100), 1)}


async def _btc_ath() -> Optional[float]:
    try:
        return await market.ath_usd("BTC")
    except Exception:  # noqa: BLE001 — the cycle meter still works without the high
        return None


async def build_pulse(d) -> dict:
    syms = ["BTC", "ETH", "SOL", "XRP"]
    px = await market.prices(syms)
    fx, _ = await usd_inr(d)
    g = await market.global_stats()
    fg = await market.fear_greed()
    etf = await d.etf_flows.find_one({}, sort=[("date", -1)])
    btc = px.get("BTC", {})
    return {"coins": [{"symbol": s, "price_usd": smart_round(px[s]["price_usd"]),
                       "price_inr": round(px[s]["price_usd"] * fx, 2), "change_24h": r2(px[s].get("change_24h"))}
                      for s in syms if s in px],
            "total_mcap_usd": g.get("total_mcap_usd"), "btc_dominance_pct": r2(g.get("btc_dominance_pct"), 1),
            "fear_greed": fg,
            "etf_flows": {"date": etf["date"], "net_usd_m": etf["net_usd_m"], "note": etf.get("note")} if etf else None,
            "cycle": cycle(utcnow().astimezone(IST).date(), btc.get("price_usd"), btc.get("ath_usd") or await _btc_ath()),
            "as_of": iso(utcnow())}


@router.get("/public/pulse")
async def public_pulse():
    return await build_pulse(db())


@router.get("/pulse")
async def pulse(user: dict = Depends(user_dep())):
    await plans.require(db(), user, "pulse")
    return await build_pulse(db())


# ------------------------------------------------------------------ watchlist ----
@router.get("/watchlist")
async def watchlist(user: dict = Depends(user_dep())):
    return {"symbols": sorted(await _watched(user))}


@router.post("/watchlist/{symbol}")
async def watch(symbol: str, user: dict = Depends(user_dep())):
    await plans.require(db(), user, "watchlist")
    sym = symbol.upper()[:15]
    if not await market.search(sym):
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": f"We couldn't find {sym}."})
    w = await db().watchlists.find_one({"_id": str(user["_id"])}) or {}
    if len(w.get("symbols") or []) >= 30 and sym not in w.get("symbols", []):
        raise HTTPException(status_code=400, detail={"code": "too_many", "msg": "Your watchlist holds up to 30 coins."})
    await db().watchlists.update_one({"_id": str(user["_id"])}, {"$addToSet": {"symbols": sym}}, upsert=True)
    await events.track(db(), "watchlist_added", user_id=str(user["_id"]), props={"symbol": sym})
    return {"symbols": sorted(await _watched(user))}


@router.delete("/watchlist/{symbol}")
async def unwatch(symbol: str, user: dict = Depends(user_dep())):
    await db().watchlists.update_one({"_id": str(user["_id"])}, {"$pull": {"symbols": symbol.upper()}})
    await events.track(db(), "watchlist_removed", user_id=str(user["_id"]), props={"symbol": symbol.upper()})
    return {"symbols": sorted(await _watched(user))}


# ------------------------------------------------------------------ Monday picks ----
def week_of(d: Optional[date] = None) -> str:
    d = d or utcnow().astimezone(IST).date()
    return (d - timedelta(days=d.weekday())).isoformat()


@router.get("/picks/monday")
async def monday(user: dict = Depends(user_dep())):
    await plans.require(db(), user, "monday_picks")
    if not is_on("MONDAY_PICKS"):
        return {"week_of": None, "published": False, "picks": [], "disclaimer": DISCLAIMER}
    p = await db().picks.find_one({"published": True}, sort=[("_id", -1)])
    if not p:
        return {"week_of": None, "published": False, "picks": [], "disclaimer": DISCLAIMER}
    live = await market.prices([x["symbol"] for x in p["picks"]]) if p["picks"] else {}
    out = []
    for x in p["picks"]:
        now = (live.get(x["symbol"]) or {}).get("price_usd")
        at = x.get("price_at_pick_usd")
        out.append({"symbol": x["symbol"], "name": x.get("name"), "verdict": x.get("verdict"),
                    "confidence": x.get("confidence"), "reasoning": x.get("reasoning"),
                    "price_at_pick_usd": smart_round(at), "price_now_usd": smart_round(now),
                    "change_pct": round((now / at - 1) * 100, 1) if now and at else None})
    return {"week_of": p["_id"], "published": True, "picks": out, "note": await picks_note(db(), p), "disclaimer": DISCLAIMER}


async def picks_note(d, p: dict) -> Optional[str]:
    """Said on the card when no pick is Bullish, so a Neutral coin isn't read as a tip (28 Dec)."""
    if not p["picks"] or any(x.get("verdict") == "Bullish" for x in p["picks"]):
        return None
    one = len(p["picks"]) == 1
    note = "This is a large coin to watch, not a signal to buy." if one else "These are large coins to watch, not a signal to buy."
    if await d.verdicts.find_one({"date": {"$gte": p["_id"]}, "verdict": "Bullish"}, {"_id": 1}):
        return note                                      # a coin has turned Bullish since Monday
    return "No coin is Bullish this week. " + note


def _reasoning(v: dict) -> str:
    """The call, how the price has moved, then the chair's balanced view, all from that day's verdict."""
    name, ind = v.get("name") or v["symbol"], v.get("indicators") or {}
    day = date.fromisoformat(v["date"])
    was = v.get("changed_from")
    call = f"moved from {was} to {v['verdict']}" if was else f"was {v['verdict']}"
    out = [f"On {day:%A} {day.day} {day:%b} the daily call on {name} {call}."]

    def move(x):
        return "flat" if round(x, 1) == 0 else f"{'up' if x > 0 else 'down'} {abs(x):.1f}%"
    if ind.get("chg7") is not None and ind.get("chg30") is not None:
        out.append(f"The price was {move(ind['chg7'])} over 7 days and {move(ind['chg30'])} over 30 days.")
    out.append((v.get("chair") if v.get("made_by") == "ai" else None) or v.get("summary") or "")
    return " ".join(x for x in out if x)[:800]


async def suggest_picks(d) -> list[dict]:
    """Up to two coins from the latest calls: Bullish first (most confident), then Neutral (largest first; their
    confidence says little). Never a Bearish coin, so a bad week gives one pick or none."""
    day = await latest_date(d)
    if not day:
        return []
    rows = [v async for v in d.verdicts.find({"date": day, "verdict": {"$in": ["Bullish", "Neutral"]}})]
    rows.sort(key=lambda v: (0, -v["confidence"], v.get("rank") or 999) if v["verdict"] == "Bullish"
              else (1, v.get("rank") or 999, 0))
    return [{"symbol": v["symbol"], "name": v.get("name"), "verdict": v["verdict"], "confidence": v["confidence"],
             "reasoning": _reasoning(v)} for v in rows[:2]]


PICKS_HOUR = 6                                           # IST; the daily calls start at 05:30


async def job_picks(ctx) -> dict:
    """Publishes the week's Monday Picks by itself. Runs hourly and acts once a week: from Monday 06:00, after that
    day's calls are finished; if Monday fails, the next hour or day tries again. A set the team has saved for the
    week, draft or published, is never touched."""
    if not is_on("MONDAY_PICKS"):
        return {"status": "off"}
    d, local = ctx.db, ctx.now.astimezone(IST)
    today = local.date()
    wk = week_of(today)
    if await d.picks.find_one({"_id": wk}, {"_id": 1}):
        return {"status": "kept", "week_of": wk}
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    calls_done = ctx.manual or (local.hour >= PICKS_HOUR and await d.job_runs.find_one(
        {"name": "verdicts_daily", "ok": True, "at": {"$gte": start}}, {"_id": 1}))      # written when the run ends
    if not calls_done or await latest_date(d) != today.isoformat():
        return {"status": "waiting", "week_of": wk}
    picks = await suggest_picks(d)
    px = await market.prices([p["symbol"] for p in picks]) if picks else {}
    for p in picks:
        p["price_at_pick_usd"] = (px.get(p["symbol"]) or {}).get("price_usd")
        if not p["price_at_pick_usd"]:
            raise RuntimeError(f"no price for {p['symbol']}")         # next hour tries again
    try:
        await d.picks.insert_one({"_id": wk, "published": True, "picks": picks, "auto": True, "updated_at": ctx.now})
    except DuplicateKeyError:
        return {"status": "kept", "week_of": wk}
    return {"status": "published", "week_of": wk, "coins": [p["symbol"] for p in picks]}
