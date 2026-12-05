"""My Crypto Plan (+ the real portfolio from linked exchanges).

crypto_plans {_id, user_id, goal_name, target_inr, lump_sum_inr, monthly_inr, years, risk, allocation,
              paper_started, created_at, updated_at}

Scenarios compound monthly at assumed yearly rates — always shown as assumptions, never as a promise.
The admin's rates (Admin › Settings, default bad −15%, average 15%, good 35%) describe Bitcoin. A plan's own rate
scales them by its mix: ETH, SOL and XRP move further than Bitcoin both ways (COIN_FACTOR) and USDT doesn't grow.
So Aggressive shows a bigger upside and a bigger downside than Safe (QA 10 Nov: every risk level showed the same
numbers, and the USDT cushion "grew" 35% a year).
"""
from __future__ import annotations

import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import appsettings
import market
import plans
from core.deps import user_dep
from crypto.fx import usd_inr
from growth import events
from growth.clock import utcnow
from state import db
from util import iso, smart_round

router = APIRouter(tags=["plan"])

# The four parts Deepak teaches (2X Alpha deck, Day 1 slide 91 / Day 2 slide 8): 50 / 35 / 10 / 5 is the Moderate plan.
# Risk appetite moves money between the parts (Day 2 QA, 5 Dec: every risk level showed the same split). Safe leans on
# the base coins and steady income; Aggressive on trading. Meme coins never go above Deepak's 5% ("not more than this").
PART_INFO = {
    "base": {"label": "Bitcoin, Ethereum, Solana", "engine": "Coin + Portfolio engines",
             "note": "Your base. Bought every month, by DCA."},
    "income": {"label": "DeFi and income", "engine": "Income engine",
               "note": "Staking, Shark Fin, airdrops and more. Set up on Day 2."},
    "trading": {"label": "Trading, on automation", "engine": "Trading engine",
                "note": "A strategy that buys and sells by rules. Day 2 and Day 3."},
    "meme": {"label": "Meme coins", "engine": "Last and least",
             "note": "Not more than 5%. Only coins you have put through Coin X-Ray."},
}
PART_ORDER = ("base", "income", "trading", "meme")
PART_SPLITS = {
    "safe": {"base": 55, "income": 38, "trading": 5, "meme": 2},
    "moderate": {"base": 50, "income": 35, "trading": 10, "meme": 5},
    "aggressive": {"base": 45, "income": 30, "trading": 20, "meme": 5},
}
RISK_LINE = {
    "safe": "Safe: more in Bitcoin and steady income, little in trading and meme coins. Smaller swings.",
    "moderate": "Moderate: the split Deepak teaches, 50 / 35 / 10 / 5.",
    "aggressive": "Aggressive: more in trading and in Solana. Bigger swings both ways.",
}
# The coins inside the base, as % of the whole plan (sums to the base part). Safe is mostly Bitcoin; Aggressive has
# more Solana.
ALLOCATIONS = {
    "safe": [("BTC", 33), ("ETH", 16), ("SOL", 6)],
    "moderate": [("BTC", 25), ("ETH", 15), ("SOL", 10)],
    "aggressive": [("BTC", 18), ("ETH", 14), ("SOL", 13)],
}
SPLIT_VERSION = 3
BASE_PCT = 50                      # Moderate's base part (kept for older callers)
# Assumed yearly rates for the parts that aren't the base coins (the base uses the admin's Bitcoin rates, scaled
# by its coin mix). Planning assumptions, shown on the screen, never a promise.
PART_RATES = {
    "income": {"bad": 3.0, "average": 6.0, "good": 9.0},      # staking / Earn yields: steady, but not guaranteed
    "trading": {"bad": -15.0, "average": 15.0, "good": 35.0},  # rule-based strategies: can lose in a bad year
    "meme": {"bad": -45.0, "average": 5.0, "good": 60.0},      # most meme coins go to zero; a few run
}


def split_for(risk: str) -> dict[str, int]:
    return dict(PART_SPLITS.get(risk, PART_SPLITS["moderate"]))


def allocation_for(risk: str) -> list[dict]:
    return [{"symbol": s, "pct": pct} for s, pct in ALLOCATIONS.get(risk, ALLOCATIONS["moderate"])]


LABELS = {"bad": "Bad market", "average": "Average market", "good": "Good market"}
# How far each coin tends to move relative to Bitcoin, up and down (an assumption for planning, not a measurement).
COIN_FACTOR = {"BTC": 1.0, "ETH": 1.2, "SOL": 1.5, "XRP": 1.4, "USDT": 0.0}
OTHER_COIN_FACTOR = 1.5


def mix_factor(allocation: list) -> float:
    total = sum(float(a["pct"]) for a in allocation) or 100.0
    return sum(float(a["pct"]) / total * COIN_FACTOR.get(a["symbol"], OTHER_COIN_FACTOR) for a in allocation)


def plan_rates(base: dict, allocation: list) -> dict:
    """The admin's Bitcoin rates scaled to the base coins' mix; e.g. Moderate (BTC/ETH/SOL 50/30/20) = 1.16 × Bitcoin."""
    f = mix_factor(allocation)
    return {k: round(float(base[k]) * f, 1) for k in ("bad", "average", "good")}


def part_rates(base: dict, allocation: list) -> dict[str, dict[str, float]]:
    return {"base": plan_rates(base, allocation), **PART_RATES}


def note_for(p: dict, base_rates: Optional[dict] = None) -> str:
    split = split_for(p.get("risk", "moderate"))
    r = part_rates(base_rates or {"bad": -15, "average": 15, "good": 35}, p["allocation"])
    fmt = lambda k: " / ".join(f"{r[k][x]:+g}%" for x in ("bad", "average", "good"))  # noqa: E731
    return (f"How each part is assumed to grow a year (bad / average / good market): the {split['base']}% coins "
            f"{fmt('base')}, based on Bitcoin, with Ethereum and Solana moving further both ways; DeFi and income "
            f"{fmt('income')}; trading {fmt('trading')}; meme coins {fmt('meme')}. These are assumptions to help you "
            "plan, not a promise: crypto has fallen 70–80% from its peak in past cycles and can stay down for years.")


def parts_for(p: dict) -> list[dict]:
    split = split_for(p.get("risk", "moderate"))
    out = []
    for key in PART_ORDER:
        pct = split[key]
        row = {"key": key, "pct": pct, **PART_INFO[key], "monthly_inr": round(p["monthly_inr"] * pct / 100),
               "lump_inr": round(p["lump_sum_inr"] * pct / 100)}
        if key == "base":
            row["coins"] = [{"symbol": a["symbol"], "pct": a["pct"], "monthly_inr": round(p["monthly_inr"] * a["pct"] / 100)}
                            for a in p["allocation"]]
        out.append(row)
    return out


def equivalent_rate(lump: float, monthly: float, years: int, end: float) -> float:
    """The single yearly rate that turns the same money into `end` (shown as 'if it grows X% a year')."""
    lo, hi = -95.0, 300.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if project(lump, monthly, years, mid)[-1] < end:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 1)


class PlanIn(BaseModel):
    goal_name: str = Field(..., min_length=1, max_length=60)
    target_inr: float = Field(..., ge=10_000, le=1_000_000_000)
    lump_sum_inr: float = Field(0, ge=0, le=100_000_000)
    monthly_inr: float = Field(0, ge=0, le=1_000_000)
    years: int = Field(..., ge=1, le=30)
    risk: Literal["safe", "moderate", "aggressive"] = "moderate"


def project(lump: float, monthly: float, years: int, annual_pct: float) -> list[float]:
    """Value at the end of each year."""
    r = (1 + annual_pct / 100) ** (1 / 12) - 1
    v, out = lump, []
    for m in range(1, years * 12 + 1):
        v = (v + monthly) * (1 + r)
        if m % 12 == 0:
            out.append(v)
    return out


async def portfolio_for(user: dict) -> dict:
    uid = str(user["_id"])
    from crypto import links
    holdings, linked = [], []
    async for l in db().exchange_links.find({"user_id": uid, "status": "active"}):
        try:
            ad = await links.adapter(db(), uid, l["venue"])
            bal = await ad.balances()
        except Exception:  # noqa: BLE001 — a venue hiccup shouldn't break the screen
            continue
        linked.append(l["venue"])
        for asset, qty in bal.items():
            if qty and qty > 0:
                holdings.append({"venue": l["venue"], "symbol": asset.upper(), "qty": qty})
    fx, _ = await usd_inr(db())
    px = await market.prices([h["symbol"] for h in holdings]) if holdings else {}
    total_usd = 0.0
    for h in holdings:
        p = (px.get(h["symbol"]) or {}).get("price_usd") or (1.0 if h["symbol"] in market.STABLES else 0.0)
        h["price_usd"] = smart_round(p)
        h["value_usd"] = round(h["qty"] * p, 2)
        h["value_inr"] = round(h["qty"] * p * fx, 2)
        total_usd += h["value_usd"]
    holdings = [h for h in holdings if h["value_usd"] >= 0.5]
    holdings.sort(key=lambda h: -h["value_usd"])
    vs = []
    first = await db().crypto_plans.find_one({"user_id": uid}, sort=[("created_at", 1)])
    if first and total_usd > 0:
        by = {}
        for h in holdings:
            sym = "USDT" if h["symbol"] in market.STABLES else h["symbol"]
            by[sym] = by.get(sym, 0) + h["value_usd"]
        for a in first["allocation"]:
            vs.append({"symbol": a["symbol"], "plan_pct": a["pct"], "actual_pct": round(by.get(a["symbol"], 0) / total_usd * 100, 1)})
    return {"linked": sorted(set(linked)), "holdings": holdings, "total_usd": round(total_usd, 2),
            "total_inr": round(total_usd * fx, 2), "vs_plan": vs, "as_of": iso(utcnow())}


async def shape(user: dict, p: dict, rates: dict, portfolio: Optional[dict] = None, paper: Optional[dict] = None) -> dict:
    years = p["years"]
    base_rates = rates
    # Every part grows at its own assumed rate (5 Dec): the base coins with the market, income steadily, trading and
    # meme coins with bigger swings. So the risk level changes both the split and where the plan could end up.
    prates = part_rates(rates, p["allocation"])
    split = split_for(p.get("risk", "moderate"))
    proj = {}
    for k in ("bad", "average", "good"):
        rows = [project(p["lump_sum_inr"] * split[part] / 100, p["monthly_inr"] * split[part] / 100, years, prates[part][k])
                for part in PART_ORDER]
        proj[k] = [sum(r[y] for r in rows) for y in range(years)]
    rates = {k: equivalent_rate(p["lump_sum_inr"], p["monthly_inr"], years, proj[k][-1]) for k in proj}
    yearly = [{"year": y + 1, "invested_inr": round(p["lump_sum_inr"] + p["monthly_inr"] * 12 * (y + 1)),
               "bad_inr": round(proj["bad"][y]), "average_inr": round(proj["average"][y]), "good_inr": round(proj["good"][y])}
              for y in range(years)]
    scen = [{"key": k, "label": LABELS[k], "annual_pct": rates[k], "end_value_inr": round(proj[k][-1]),
             "reaches_goal": proj[k][-1] >= p["target_inr"]} for k in ("bad", "average", "good")]
    # Only real money counts towards the goal. Paper Money always starts at ₹1 lakh whatever the plan says, so it
    # showed a ₹1 lakh goal as 99% done on day one (5 Dec). It is reported on its own as "practice".
    value, source = 0.0, "none"
    if portfolio and portfolio.get("total_inr"):
        value, source = portfolio["total_inr"], "portfolio"
    practice = None
    if paper and paper.get("plan_id") == p["_id"] and paper.get("started_at"):
        practice = {"value_inr": round(paper["value_inr"], 2), "start_inr": paper.get("start_inr"),
                    "pnl_inr": paper.get("pnl_inr"), "pnl_pct": paper.get("pnl_pct")}
    return {"id": p["_id"], "goal_name": p["goal_name"], "target_inr": p["target_inr"], "lump_sum_inr": p["lump_sum_inr"],
            "monthly_inr": p["monthly_inr"], "years": years, "risk": p["risk"],
            "allocation": [{"symbol": s, "pct": pct} for s, pct in ((a["symbol"], a["pct"]) for a in p["allocation"])],
            "parts": parts_for(p),
            "invested_total_inr": round(p["lump_sum_inr"] + p["monthly_inr"] * 12 * years), "scenarios": scen,
            "yearly": yearly,
            "goal_progress": {"value_inr": round(value, 2), "pct": round(min(100.0, value / p["target_inr"] * 100), 1) if value else 0.0,
                              "source": source},
            "practice": practice,
            "paper_started": bool(p.get("paper_started")), "created_at": iso(p.get("created_at")),
            "split": split_for(p.get("risk", "moderate")), "risk_line": RISK_LINE.get(p.get("risk", "moderate")),
            "note": note_for(p, base_rates)}


async def _context(user: dict) -> tuple[dict, Optional[dict], Optional[dict]]:
    rates = (await appsettings.get(db()))["scenario_rates"]
    portfolio = None
    if await db().exchange_links.count_documents({"user_id": str(user["_id"]), "status": "active"}):
        portfolio = await portfolio_for(user)
    from features.paper import view
    paper = await view(user)
    return rates, portfolio, paper


@router.get("/plan")
async def list_plans(user: dict = Depends(user_dep())):
    info = await plans.effective_plan(db(), user)
    rates, portfolio, paper = await _context(user)
    rows = [p async for p in db().crypto_plans.find({"user_id": str(user["_id"])}).sort("created_at", 1)]
    for p in rows:                       # plans saved before the four-part split get the new coin split (4 Dec)
        if p.get("split_v") != SPLIT_VERSION:
            p["allocation"], p["split_v"] = allocation_for(p.get("risk", "moderate")), SPLIT_VERSION
            await db().crypto_plans.update_one({"_id": p["_id"]}, {"$set": {"allocation": p["allocation"],
                                                                           "split_v": SPLIT_VERSION}})
    return {"plans": [await shape(user, p, rates, portfolio, paper) for p in rows], "max": plans.PLANS_MAX[info["plan"]]}


def _doc(body: PlanIn) -> dict:
    return {"goal_name": body.goal_name.strip(), "target_inr": body.target_inr, "lump_sum_inr": body.lump_sum_inr,
            "monthly_inr": body.monthly_inr, "years": body.years, "risk": body.risk,
            "allocation": allocation_for(body.risk), "split_v": SPLIT_VERSION}


@router.post("/plan")
async def create(body: PlanIn, user: dict = Depends(user_dep())):
    uid = str(user["_id"])
    info = await plans.effective_plan(db(), user)
    mx = plans.PLANS_MAX[info["plan"]]
    if await db().crypto_plans.count_documents({"user_id": uid}) >= mx:
        if mx >= plans.PLANS_MAX["pro"]:   # a higher plan wouldn't hold more: nothing to upgrade to
            raise HTTPException(status_code=400, detail={
                "code": "plans_full", "msg": f"You can keep up to {mx} crypto plans. Delete one to make a new one."})
        raise HTTPException(status_code=403, detail={
            "code": "locked", "feature": "plan", "plan_needed": "pro",
            "msg": f"Your plan holds {mx} crypto plan{'s' if mx > 1 else ''}. The ₹5,000 plan holds {plans.PLANS_MAX['pro']}."})
    if body.lump_sum_inr <= 0 and body.monthly_inr <= 0:
        raise HTTPException(status_code=400, detail={"code": "no_amount", "msg": "Add a one-time amount or a monthly amount."})
    now = utcnow()
    p = {"_id": uuid.uuid4().hex[:16], "user_id": uid, **_doc(body), "paper_started": False, "created_at": now, "updated_at": now}
    await db().crypto_plans.insert_one(p)
    await events.track(db(), "plan_saved", user_id=uid, props={"risk": body.risk})
    rates, portfolio, paper = await _context(user)
    return await shape(user, p, rates, portfolio, paper)


@router.put("/plan/{plan_id}")
async def update(plan_id: str, body: PlanIn, user: dict = Depends(user_dep())):
    uid = str(user["_id"])
    p = await db().crypto_plans.find_one({"_id": plan_id, "user_id": uid})
    if not p:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "Plan not found."})
    p.update(_doc(body), updated_at=utcnow())
    await db().crypto_plans.replace_one({"_id": plan_id}, p)
    await events.track(db(), "plan_saved", user_id=uid, props={"risk": body.risk})
    rates, portfolio, paper = await _context(user)
    return await shape(user, p, rates, portfolio, paper)


@router.delete("/plan/{plan_id}")
async def delete(plan_id: str, user: dict = Depends(user_dep())):
    await db().crypto_plans.delete_one({"_id": plan_id, "user_id": str(user["_id"])})
    return {"ok": True}


@router.get("/portfolio")
async def portfolio(user: dict = Depends(user_dep())):
    return await portfolio_for(user)
