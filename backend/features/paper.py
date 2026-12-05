"""Paper Money: ₹1,00,000 of practice money, started from a crypto plan (or a basket). It behaves like an exchange
account: live prices, a 0.1% fee on every buy and sell (KuCoin's spot fee), average buy price, realised and unrealised
profit, an Earn wallet where staking pays rewards by the second, and a comparison with simply holding Bitcoin.

Starting from a plan puts all four parts to work (Day 2 QA, 5 Dec: only the base coins were bought and the rest sat
as cash): the base coins, the income part (SOL staking, USDT Earn, KCS for Hodler airdrops), Deepak's meme coins with
a use behind them, and the trading part as the trading wallet's cash.

paper {_id: uid, start_inr, cash_inr, positions: {SYM: {qty, cost_inr}}, earn: {KEY: {asset, qty, apr, since,
       cost_inr, label, kind}}, fees_inr, bench: {btc_inr}, plan_id, plan_split (the plan's split when started or
       last rebalanced), started_at, trades: [...]}
paper_history {_id: "<uid>:<date>", user_id, date, value_inr}
paper_ticks {user_id, at, value_inr}          intraday points for the chart, at most one every 2 minutes
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import market
import plans
from core.deps import user_dep
from crypto.fx import usd_inr
from growth import events
from growth.clock import IST, utcnow
from state import db
from util import iso, smart_round

router = APIRouter(tags=["paper"])
START_INR = 100_000.0
FEE_RATE = 0.001                 # 0.1% a side, like KuCoin spot
MIN_TRADE_INR = 100.0
TICK_EVERY_S = 120
# Coins Paper Money can trade, in the order the trade form lists them (sent to the form as `tradable`).
TRADABLE_ORDER = ("BTC", "ETH", "SOL", "XRP", "BNB", "KCS", "DOGE", "ADA", "TRX", "LINK", "AVAX", "SUI", "TON", "DOT",
                  "LTC", "NEAR", "SHIB", "PEPE", "WIF", "BONK", "PENGU", "FLOKI")
TRADABLE = set(TRADABLE_ORDER)
# Deepak's meme coins "with a use behind them" (Day 1 slide 71). The meme part is split evenly between them.
MEME_BASKET = ("BONK", "PENGU", "FLOKI")
# The income part (Day 2 slides 32–35): staking, a principal-protected USDT product, and KCS for Hodler airdrops.
# Practice rates: real rates change daily and are shown on the exchange before you enter.
INCOME_SPLIT = [
    {"key": "SOL-stake", "asset": "SOL", "share": 0.5, "apr": 6.0, "kind": "staking", "label": "SOL staking"},
    {"key": "USDT-earn", "asset": "USDT", "share": 0.3, "apr": 5.0, "kind": "earn",
     "label": "USDT Earn (principal protected)"},
    {"key": "KCS", "asset": "KCS", "share": 0.2, "apr": None, "kind": "hold", "label": "KCS, held for Hodler airdrops"},
]
PART_LABEL = {"base": "Bitcoin, Ethereum, Solana", "income": "DeFi and income", "trading": "Trading wallet",
              "meme": "Meme coins"}


def _trade(at, symbol: str, side: str, qty: float, price_inr: float, note: str, *, cost_inr: Optional[float] = None,
           fee_inr: float = 0.0) -> dict:
    """One fill in the trade log, shaped like a real exchange fill (order id, quantity, price, total, fee). Sells also
    keep the realised profit or loss against the average buy price, after the fee."""
    import uuid
    t = {"id": "PM" + uuid.uuid4().hex[:10].upper(), "at": at, "symbol": symbol, "side": side, "qty": qty,
         "inr": qty * price_inr, "price_inr": price_inr, "note": note, "fee_inr": fee_inr}
    if side == "sell" and cost_inr is not None:
        t["pnl_inr"] = qty * price_inr - fee_inr - cost_inr
    return t


def _source(note: str) -> str:
    n = (note or "").strip()
    low = n.lower()
    if low == "manual":
        return "Your trade"
    if low == "plan start":
        return "Plan start"
    if low.startswith("rebalance"):
        return "Rebalance to plan"
    if low.startswith("basket "):
        return "Basket: " + n[7:]
    if low.startswith("stake") or low.startswith("earn"):
        return "Earn: " + n.split(" ", 1)[-1] if " " in n else "Earn"
    if low.startswith("redeem"):
        return "Earn: redeemed"
    return n[:1].upper() + n[1:] if n else "Trade"


def trade_log(doc: dict, limit: int = 200) -> list[dict]:
    """Newest first. Trades saved before 1 Dec have no id, quantity or P&L: quantity is worked out from amount and
    price, and their P&L stays empty rather than guessed."""
    out = []
    for i, t in enumerate(reversed((doc.get("trades") or [])[-limit:])):
        price = float(t.get("price_inr") or 0)
        amount = float(t.get("inr") or 0)
        qty = t.get("qty")
        if qty is None:
            qty = amount / price if price else 0.0
        out.append({"id": t.get("id") or f"PM-OLD-{len(doc.get('trades') or []) - i}", "at": iso(t.get("at")),
                    "symbol": t.get("symbol"), "side": t.get("side"), "qty": qty, "price_inr": smart_round(price),
                    "amount_inr": round(amount, 2), "fee_inr": round(float(t.get("fee_inr") or 0), 2), "status": "filled",
                    "pnl_inr": round(t["pnl_inr"], 2) if t.get("pnl_inr") is not None else None,
                    "source": _source(t.get("note"))})
    return out


class TradeIn(BaseModel):
    symbol: str = Field(..., max_length=15)
    side: Literal["buy", "sell"]
    amount_inr: float = Field(..., gt=0, le=10_000_000)


class StartIn(BaseModel):
    plan_id: str = Field(..., max_length=64)


async def _quotes(syms: list[str]) -> dict[str, dict]:
    """{SYM: {price_inr, change_24h}} at live prices. USDT is priced at the rupee rate."""
    syms = sorted(set(syms))
    if not syms:
        return {}
    fx, _ = await usd_inr(db())
    out = {}
    if "USDT" in syms:
        out["USDT"] = {"price_inr": fx, "change_24h": 0.0}
    coins = [s for s in syms if s != "USDT"]
    px = await market.prices(coins) if coins else {}
    for s in coins:
        q = px.get(s) or {}
        if q.get("price_usd"):
            out[s] = {"price_inr": q["price_usd"] * fx, "change_24h": q.get("change_24h")}
    return out


async def _prices_inr(syms: list[str]) -> dict[str, float]:
    return {s: q["price_inr"] for s, q in (await _quotes(syms)).items()}


def _earned_qty(e: dict, now) -> float:
    """Staking and Earn pay by the second at the practice rate (simple interest, like a flexible product)."""
    if not e.get("apr"):
        return float(e["qty"])
    from growth.clock import as_utc
    days = max(0.0, (as_utc(now) - as_utc(e["since"])).total_seconds() / 86400)
    return float(e["qty"]) * (1 + e["apr"] / 100 * days / 365)


def _value(doc: dict, q: dict[str, dict], now) -> float:
    total = float(doc.get("cash_inr") or 0)
    for s, p in (doc.get("positions") or {}).items():
        total += p["qty"] * (q.get(s) or {}).get("price_inr", 0.0)
    for e in (doc.get("earn") or {}).values():
        total += _earned_qty(e, now) * (q.get(e["asset"]) or {}).get("price_inr", 0.0)
    return total


def _syms(doc: dict) -> list[str]:
    return list((doc.get("positions") or {}).keys()) + [e["asset"] for e in (doc.get("earn") or {}).values()]


async def _plan_parts(uid: str, doc: dict) -> dict[str, str]:
    """Which part of the plan each coin belongs to: the plan's base coins, the meme basket, KCS (income)."""
    base = set()
    if doc.get("plan_id"):
        plan = await db().crypto_plans.find_one({"_id": doc["plan_id"], "user_id": uid}, {"allocation": 1})
        base = {a["symbol"] for a in (plan or {}).get("allocation") or []}
    out = {s: "base" for s in base}
    out.update({s: "meme" for s in MEME_BASKET if s not in base})
    out["KCS"] = "income"
    return out


async def _tick(uid: str, value: float, now) -> list[dict]:
    """Keep a point every 2 minutes so the chart moves within the first day; return the last 36 hours."""
    from datetime import timedelta
    last = await db().paper_ticks.find_one({"user_id": uid}, sort=[("at", -1)])
    from growth.clock import as_utc
    if not last or (as_utc(now) - as_utc(last["at"])).total_seconds() >= TICK_EVERY_S:
        await db().paper_ticks.insert_one({"user_id": uid, "at": now, "value_inr": round(value, 2)})
    since = now - timedelta(hours=36)
    rows = [{"at": iso(t["at"]), "value_inr": t["value_inr"]}
            async for t in db().paper_ticks.find({"user_id": uid, "at": {"$gte": since}}).sort("at", 1).limit(1200)]
    if not rows or rows[-1]["value_inr"] != round(value, 2):
        rows.append({"at": iso(now), "value_inr": round(value, 2)})
    return rows


async def view(user: dict, doc: Optional[dict] = None) -> dict:
    uid = str(user["_id"])
    doc = doc or await db().paper.find_one({"_id": uid})
    can_trade = plans.plan_allows((await plans.effective_plan(db(), user))["plan"], "paper_trade")
    if not doc:
        return {"start_inr": START_INR, "cash_inr": START_INR, "value_inr": START_INR, "pnl_inr": 0.0, "pnl_pct": 0.0,
                "positions": [], "earn": [], "history": [], "ticks": [], "trades": [], "plan_id": None,
                "can_trade": can_trade, "started_at": None, "tradable": list(TRADABLE_ORDER), "fee_pct": FEE_RATE * 100,
                "min_trade_inr": MIN_TRADE_INR}
    now = utcnow()
    bench_sym = ["BTC"] if (doc.get("bench") or {}).get("btc_inr") else []
    q = await _quotes(_syms(doc) + bench_sym)
    part_of = await _plan_parts(uid, doc)
    rows, coins_val, unreal = [], 0.0, 0.0
    parts = {k: 0.0 for k in PART_LABEL}
    for s, p in sorted((doc.get("positions") or {}).items(), key=lambda kv: -kv[1]["qty"] * (q.get(kv[0]) or {}).get("price_inr", 0)):
        price = (q.get(s) or {}).get("price_inr", 0.0)
        val = p["qty"] * price
        coins_val += val
        avg = p["cost_inr"] / p["qty"] if p["qty"] else 0
        pnl = val - p["cost_inr"]
        unreal += pnl
        part = part_of.get(s, "trading")
        parts[part] += val
        rows.append({"symbol": s, "qty": p["qty"], "avg_price_inr": smart_round(avg), "price_inr": smart_round(price),
                     "value_inr": round(val, 2), "cost_inr": round(p["cost_inr"], 2), "pnl_inr": round(pnl, 2),
                     "pnl_pct": round((price / avg - 1) * 100, 2) if avg else 0.0,
                     "change_24h": (q.get(s) or {}).get("change_24h"), "part": part})
    earn_rows, earn_val = [], 0.0
    for key, e in (doc.get("earn") or {}).items():
        price = (q.get(e["asset"]) or {}).get("price_inr", 0.0)
        qty_now = _earned_qty(e, now)
        reward = qty_now - e["qty"]
        val = qty_now * price
        earn_val += val
        unreal += val - e["cost_inr"]
        parts["income"] += val
        earn_rows.append({"key": key, "asset": e["asset"], "label": e.get("label") or e["asset"], "kind": e.get("kind"),
                          "apr": e.get("apr"), "qty": qty_now, "principal_qty": e["qty"], "reward_qty": reward,
                          "reward_inr": round(reward * price, 4), "price_inr": smart_round(price),
                          "value_inr": round(val, 2), "cost_inr": round(e["cost_inr"], 2),
                          "pnl_inr": round(val - e["cost_inr"], 2), "since": iso(e["since"]),
                          "per_day_inr": round(e["qty"] * (e.get("apr") or 0) / 100 / 365 * price, 2)})
    cash = float(doc["cash_inr"])
    parts["trading"] += cash
    total = cash + coins_val + earn_val
    start = doc.get("start_inr", START_INR)
    hist = [{"date": h["date"], "value_inr": round(h["value_inr"], 2)}
            async for h in db().paper_history.find({"user_id": uid}).sort("date", 1).limit(400)]
    today = now.astimezone(IST).date().isoformat()
    if not hist or hist[-1]["date"] != today:
        hist.append({"date": today, "value_inr": round(total, 2)})
    realised = sum(float(t.get("pnl_inr") or 0) for t in doc.get("trades") or [] if t.get("side") == "sell")
    bench = None
    bd = doc.get("bench") or {}
    b0 = bd.get("btc_inr")
    # What the comparison starts from: the money at that moment (₹1 lakh at a start; the whole value at a rebalance).
    # Early 5 Dec versions kept no base: right only for accounts started that day (5 Dec live test: an account
    # started in Nov compared its ₹64,000 with ₹1 lakh in Bitcoin from today).
    base = bd.get("base_inr") or (start if iso(doc.get("started_at") or now)[:10] >= "2026-12-05" else None)
    if b0 and base and (q.get("BTC") or {}).get("price_inr"):
        bval = base * (1 - FEE_RATE) * q["BTC"]["price_inr"] / b0     # the same 0.1% fee to buy it
        bench = {"symbol": "BTC", "base_inr": round(base, 2), "since": iso(bd.get("since") or doc.get("started_at")),
                 "value_inr": round(bval, 2), "pnl_pct": round((bval / base - 1) * 100, 2),
                 "ahead_inr": round(total - bval, 2)}
    return {"start_inr": start, "cash_inr": round(cash, 2), "value_inr": round(total, 2),
            "coins_inr": round(coins_val, 2), "earn_inr": round(earn_val, 2),
            "pnl_inr": round(total - start, 2), "pnl_pct": round((total / start - 1) * 100, 2),
            "unrealised_inr": round(unreal, 2), "realised_inr": round(realised, 2),
            "fees_inr": round(float(doc.get("fees_inr") or 0), 2), "fee_pct": FEE_RATE * 100, "min_trade_inr": MIN_TRADE_INR,
            "parts": [{"key": k, "label": PART_LABEL[k], "value_inr": round(v, 2), "pct": round(v / total * 100, 1) if total else 0}
                      for k, v in parts.items()],
            "positions": rows, "earn": earn_rows, "bench": bench, "history": hist, "ticks": await _tick(uid, total, now),
            "plan_id": doc.get("plan_id"), "can_trade": can_trade, "tradable": list(TRADABLE_ORDER),
            "started_at": iso(doc.get("started_at")), "plan_drift": await _plan_drift(uid, doc), "trades": trade_log(doc),
            "as_of": iso(now)}


async def _plan_drift(uid: str, doc: dict) -> Optional[dict]:
    """When the plan this practice money was started from has changed since (the member edited it, e.g.
    Moderate → Safe, or it was started before the four parts went in on 5 Dec), say so, so the screen can offer to
    rebalance. Trades the member made on purpose are never undone without asking (QA 10 Nov)."""
    if not doc.get("plan_id"):
        return None
    plan = await db().crypto_plans.find_one({"_id": doc["plan_id"], "user_id": uid})
    if not plan:
        return None
    if doc.get("plan_split") == split_of(plan):
        return None
    from features.plan import split_for
    sp = split_for(plan.get("risk", "moderate"))
    risk = {"safe": "Safe", "moderate": "Moderate", "aggressive": "Aggressive"}.get(plan.get("risk"), "Moderate")
    msg = (f'"{plan.get("goal_name") or "Your plan"}" ({risk}) is {sp["base"]}% Bitcoin, Ethereum and Solana, '
           f'{sp["income"]}% DeFi and income, {sp["trading"]}% trading and {sp["meme"]}% meme coins. '
           "Rebalance to put your practice money into all four parts.")
    return {"plan_id": plan["_id"], "goal_name": plan.get("goal_name"), "msg": msg,
            "plan_split": [{"symbol": a["symbol"], "pct": a["pct"]} for a in plan["allocation"]],
            "not_in_plan": [], "missing": []}


def split_of(plan: dict) -> dict:
    """What a practice account was built from: the plan's risk level and coins (and the four-part version)."""
    return {"v": 3, "risk": plan.get("risk", "moderate"),
            **{a["symbol"]: a["pct"] for a in plan.get("allocation") or [] if a.get("pct")}}


def targets(plan: dict, total_inr: float) -> tuple[dict[str, float], list[dict], float]:
    """How a plan's four parts become practice holdings: (coin buys in ₹, Earn subscriptions, cash kept)."""
    from features.plan import split_for
    sp = split_for(plan.get("risk", "moderate"))
    buys: dict[str, float] = {}
    for a in plan.get("allocation") or []:
        buys[a["symbol"]] = buys.get(a["symbol"], 0) + total_inr * a["pct"] / 100
    income = total_inr * sp["income"] / 100
    earns = []
    for it in INCOME_SPLIT:
        amt = income * it["share"]
        if it["kind"] == "hold":
            buys[it["asset"]] = buys.get(it["asset"], 0) + amt
        else:
            earns.append({**it, "inr": amt})
    meme = total_inr * sp["meme"] / 100
    for m in MEME_BASKET:
        buys[m] = buys.get(m, 0) + meme / len(MEME_BASKET)
    cash = total_inr - sum(buys.values()) - sum(e["inr"] for e in earns)
    return buys, earns, cash


def _buy(doc: dict, s: str, amt: float, price: float, now, note: str) -> None:
    fee = amt * FEE_RATE
    qty = (amt - fee) / price
    p = doc["positions"].setdefault(s, {"qty": 0.0, "cost_inr": 0.0})
    p["qty"] += qty
    p["cost_inr"] += amt
    doc["cash_inr"] -= amt
    doc["fees_inr"] = float(doc.get("fees_inr") or 0) + fee
    doc["trades"] = (doc.get("trades") or [])[-199:] + [_trade(now, s, "buy", qty, price, note, fee_inr=fee)]


def _sell(doc: dict, s: str, qty: float, price: float, now, note: str) -> float:
    p = doc["positions"][s]
    qty = min(qty, p["qty"])
    frac = qty / p["qty"] if p["qty"] else 1
    cost_sold = p["cost_inr"] * frac
    gross = qty * price
    fee = gross * FEE_RATE
    p["cost_inr"] -= cost_sold
    p["qty"] -= qty
    doc["cash_inr"] += gross - fee
    doc["fees_inr"] = float(doc.get("fees_inr") or 0) + fee
    if p["qty"] <= 1e-12 or p["cost_inr"] <= 1e-9 and p["qty"] * price < 0.01:
        doc["positions"].pop(s)
    doc["trades"] = (doc.get("trades") or [])[-199:] + [_trade(now, s, "sell", qty, price, note, cost_inr=cost_sold, fee_inr=fee)]
    return gross - fee


def _stake(doc: dict, e: dict, amt: float, price: float, now, note: str = "") -> None:
    """Move rupees into an Earn product: USDT is bought at the rupee rate with no fee (P2P); SOL is bought (fee) and
    then staked."""
    fee = amt * FEE_RATE if e["asset"] != "USDT" else 0.0
    qty = (amt - fee) / price
    doc["cash_inr"] -= amt
    doc["fees_inr"] = float(doc.get("fees_inr") or 0) + fee
    cur = (doc.setdefault("earn", {})).get(e["key"])
    if cur:                                       # topping up: fold the rewards so far into the new principal
        cur["qty"], cur["since"] = _earned_qty(cur, now) + qty, now
        cur["cost_inr"] += amt
    else:
        doc["earn"][e["key"]] = {"asset": e["asset"], "qty": qty, "apr": e["apr"], "since": now, "cost_inr": amt,
                                 "label": e["label"], "kind": e["kind"]}
    doc["trades"] = (doc.get("trades") or [])[-199:] + [_trade(now, e["asset"], "buy", qty, price, note or f"stake {e['label']}",
                                                               fee_inr=fee)]


async def apply_plan(doc: dict, plan: dict, total_inr: float, note: str) -> dict:
    buys, earns, _ = targets(plan, total_inr)
    q = await _prices_inr(list(buys) + [e["asset"] for e in earns] + ["BTC"])
    # A small coin without a live price right now (KCS, a meme coin) must not stop the whole start on a live
    # session: its slice stays in the trading wallet. The plan's own coins and SOL staking still need a price.
    base = {a["symbol"] for a in plan.get("allocation") or []}
    for s in [s for s in buys if s not in q and s not in base]:
        buys.pop(s)
    missing = [s for s in list(buys) + [e["asset"] for e in earns] if s not in q]
    if missing:
        raise HTTPException(status_code=503, detail={"code": "no_price",
                                                     "msg": f"No live price for {', '.join(missing)} right now. Try again in a minute."})
    now = utcnow()
    for s, amt in buys.items():
        if amt > 0:
            _buy(doc, s, amt, q[s], now, note)
    for e in earns:
        if e["inr"] > 0:
            _stake(doc, e, e["inr"], q[e["asset"]], now, note)
    doc["cash_inr"] = max(0.0, doc["cash_inr"])
    # The Bitcoin comparison starts here, from the money just put to work (a start or a rebalance).
    doc["bench"] = {"btc_inr": q.get("BTC"), "base_inr": total_inr, "since": now} if q.get("BTC") else None
    doc["plan_id"] = plan["_id"]
    doc["plan_split"] = split_of(plan)
    return doc


async def buy_many(user: dict, amounts_inr: dict[str, float], *, plan_id: Optional[str] = None, fresh: bool = False,
                   note: str = "") -> dict:
    """Buy several coins at live prices (used by basket practice)."""
    uid = str(user["_id"])
    return await _retrying(lambda: _buy_many_once(uid, amounts_inr, plan_id=plan_id, fresh=fresh, note=note))


async def _buy_many_once(uid: str, amounts_inr: dict[str, float], *, plan_id, fresh, note) -> dict:
    now = utcnow()
    cur = await db().paper.find_one({"_id": uid})
    doc = None if fresh else cur
    new = not doc
    if new:
        doc = _fresh(uid, now)
        if cur is not None:                      # a fresh start replaces the account: still one writer at a time
            doc["rev"] = cur.get("rev")
            if doc["rev"] is None:
                doc.pop("rev")
    total = sum(amounts_inr.values())
    if total > doc["cash_inr"] + 0.01:
        raise HTTPException(status_code=400, detail={"code": "not_enough_cash",
                                                     "msg": f"Not enough practice cash (₹{doc['cash_inr']:,.0f} left)."})
    px = await _prices_inr([s for s in amounts_inr if s != "USDT"] + (["BTC"] if new else []))
    for s, amt in amounts_inr.items():
        if s == "USDT" or amt <= 0:
            continue
        if s not in px:
            raise HTTPException(status_code=400, detail={"code": "no_price", "msg": f"No price for {s} right now."})
        _buy(doc, s, amt, px[s], now, note)
    if new and px.get("BTC"):
        doc["bench"] = {"btc_inr": px["BTC"], "base_inr": START_INR, "since": now}
    if plan_id:
        doc["plan_id"] = plan_id
    await _save(doc, upsert=True)
    return doc


def _fresh(uid: str, now) -> dict:
    return {"_id": uid, "start_inr": START_INR, "cash_inr": START_INR, "positions": {}, "earn": {}, "fees_inr": 0.0,
            "started_at": now, "trades": [], "plan_id": None}


class _Conflict(Exception):
    """Someone else changed this practice account between our read and our write."""


async def _save(doc: dict, *, upsert: bool = False) -> None:
    """Write a practice account only if nobody changed it since it was read (its `rev`). 5 Dec live test: six trades
    sent at once were all answered "filled" but only two were kept, because each request wrote back the whole
    account it had read. A clash raises _Conflict and the caller re-reads and redoes the trade."""
    from pymongo.errors import DuplicateKeyError
    old = doc.get("rev")
    flt = {"_id": doc["_id"], "rev": old} if old is not None else {"_id": doc["_id"], "rev": {"$exists": False}}
    doc["rev"] = (old or 0) + 1
    try:
        res = await db().paper.replace_one(flt, doc, upsert=upsert)
    except DuplicateKeyError:                    # upsert found the account changed under it
        doc["rev"] = old
        raise _Conflict()
    if not upsert and not res.matched_count:
        doc["rev"] = old
        raise _Conflict()


async def _retrying(fn):
    """Run one read-change-write of a practice account, redoing it on a clash (two taps, two tabs, two workers)."""
    import asyncio
    for i in range(6):
        try:
            return await fn()
        except _Conflict:
            await asyncio.sleep(0.03 * (i + 1))
    raise HTTPException(status_code=409, detail={"code": "busy", "msg": "Your practice account was busy. Try again."})


@router.get("/paper")
async def get_paper(user: dict = Depends(user_dep())):
    return await view(user)


@router.post("/paper/start")
async def start(body: StartIn, user: dict = Depends(user_dep())):
    uid = str(user["_id"])
    plan = await db().crypto_plans.find_one({"_id": body.plan_id, "user_id": uid})
    if not plan:
        raise HTTPException(status_code=404, detail={"code": "no_plan", "msg": "Make a plan first."})
    doc = await apply_plan(_fresh(uid, utcnow()), plan, START_INR, "plan start")
    cur = await db().paper.find_one({"_id": uid}, {"rev": 1})
    doc["rev"] = int((cur or {}).get("rev") or 0) + 1         # a trade still in flight on the old account now clashes
    await db().paper.replace_one({"_id": uid}, doc, upsert=True)
    await db().paper_history.delete_many({"user_id": uid})
    await db().paper_ticks.delete_many({"user_id": uid})
    await db().crypto_plans.update_one({"_id": body.plan_id}, {"$set": {"paper_started": True}})
    await events.track(db(), "paper_started", user_id=uid)
    return await view(user, doc)


@router.post("/paper/trade")
async def trade(body: TradeIn, user: dict = Depends(user_dep())):
    await plans.require(db(), user, "paper_trade")
    sym = body.symbol.upper()
    if sym not in TRADABLE:
        raise HTTPException(status_code=400, detail={"code": "not_tradable", "msg": f"{sym} isn't in Paper Money. Try a top coin."})
    if body.amount_inr < MIN_TRADE_INR:
        raise HTTPException(status_code=400, detail={"code": "too_small", "msg": f"The smallest practice trade is ₹{MIN_TRADE_INR:,.0f}."})
    uid = str(user["_id"])
    if body.side == "buy":
        doc = await buy_many(user, {sym: body.amount_inr}, note="manual")
    else:
        doc = await _retrying(lambda: _sell_once(uid, sym, body.amount_inr))
    await events.track(db(), "paper_trade", user_id=uid, props={"symbol": sym, "side": body.side})
    return await view(user, doc)


async def _sell_once(uid: str, sym: str, amount_inr: float) -> dict:
    doc = await db().paper.find_one({"_id": uid})
    if not doc or sym not in (doc.get("positions") or {}):
        raise HTTPException(status_code=400, detail={"code": "no_position", "msg": f"You don't hold {sym} in Paper Money."})
    px = (await _prices_inr([sym])).get(sym)
    if not px:
        raise HTTPException(status_code=503, detail={"code": "no_price", "msg": f"No live price for {sym} right now."})
    p = doc["positions"][sym]
    # "Sell ₹X" sells coins worth ₹X at the live price; asking for more than you hold sells it all.
    qty = p["qty"] if amount_inr >= p["qty"] * px * 0.999 else amount_inr / px
    _sell(doc, sym, qty, px, utcnow(), "manual")
    await _save(doc)
    return doc


@router.post("/paper/earn/{key}/redeem")
async def redeem(key: str, user: dict = Depends(user_dep())):
    """Take an Earn product out: principal plus rewards, sold back to rupees at the live price (flexible, no fee
    for USDT; SOL is unstaked and sold with the usual fee)."""
    uid = str(user["_id"])
    doc = await _retrying(lambda: _redeem_once(uid, key))
    await events.track(db(), "paper_redeem", user_id=uid, props={"key": key})
    return await view(user, doc)


async def _redeem_once(uid: str, key: str) -> dict:
    doc = await db().paper.find_one({"_id": uid})
    e = ((doc or {}).get("earn") or {}).get(key)
    if not e:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "That Earn product isn't in your Paper Money."})
    px = (await _prices_inr([e["asset"]])).get(e["asset"])
    if not px:
        raise HTTPException(status_code=503, detail={"code": "no_price", "msg": f"No live price for {e['asset']} right now."})
    now = utcnow()
    qty = _earned_qty(e, now)
    gross = qty * px
    fee = 0.0 if e["asset"] == "USDT" else gross * FEE_RATE
    doc["cash_inr"] += gross - fee
    doc["fees_inr"] = float(doc.get("fees_inr") or 0) + fee
    doc["earn"].pop(key)
    doc["trades"] = (doc.get("trades") or [])[-199:] + [_trade(now, e["asset"], "sell", qty, px, f"redeem {e.get('label')}",
                                                               cost_inr=e["cost_inr"], fee_inr=fee)]
    await _save(doc)
    return doc


@router.post("/paper/rebalance")
async def rebalance(user: dict = Depends(user_dep())):
    """Sell everything at live prices, take Earn out, and rebuild the linked plan's four parts with the total. The
    value history and trade log are kept."""
    uid = str(user["_id"])
    doc = await _retrying(lambda: _rebalance_once(uid))
    await events.track(db(), "paper_rebalanced", user_id=uid)
    return await view(user, doc)


async def _rebalance_once(uid: str) -> dict:
    doc = await db().paper.find_one({"_id": uid})
    if not doc or not doc.get("plan_id"):
        raise HTTPException(status_code=400, detail={"code": "no_paper", "msg": "Start Paper Money from a plan first."})
    plan = await db().crypto_plans.find_one({"_id": doc["plan_id"], "user_id": uid})
    if not plan:
        raise HTTPException(status_code=404, detail={"code": "no_plan", "msg": "The plan this practice money follows was deleted."})
    pos = doc.get("positions") or {}
    earn = doc.get("earn") or {}
    px = await _prices_inr(list(pos) + [e["asset"] for e in earn.values()])
    missing = [s for s in list(pos) + [e["asset"] for e in earn.values()] if s not in px]
    if missing:
        raise HTTPException(status_code=503, detail={"code": "no_price", "msg": f"No price for {', '.join(sorted(set(missing)))} right now. Try again shortly."})
    now = utcnow()
    for s in list(pos):
        _sell(doc, s, pos[s]["qty"], px[s], now, "rebalance")
    for key, e in list(earn.items()):
        qty = _earned_qty(e, now)
        gross = qty * px[e["asset"]]
        fee = 0.0 if e["asset"] == "USDT" else gross * FEE_RATE
        doc["cash_inr"] += gross - fee
        doc["fees_inr"] = float(doc.get("fees_inr") or 0) + fee
        doc["trades"] = (doc.get("trades") or [])[-199:] + [_trade(now, e["asset"], "sell", qty, px[e["asset"]],
                                                                   "rebalance", cost_inr=e["cost_inr"], fee_inr=fee)]
    doc["earn"], doc["positions"] = {}, {}
    doc = await apply_plan(doc, plan, doc["cash_inr"], "rebalance to plan")
    await _save(doc)
    return doc


@router.post("/paper/reset")
async def reset(user: dict = Depends(user_dep())):
    uid = str(user["_id"])
    await db().paper.delete_one({"_id": uid})
    await db().paper_history.delete_many({"user_id": uid})
    await db().paper_ticks.delete_many({"user_id": uid})
    await db().crypto_plans.update_many({"user_id": uid}, {"$set": {"paper_started": False}})
    return await view(user)


async def job_snapshot(ctx) -> dict:
    from pymongo import UpdateOne
    day = ctx.now.astimezone(IST).date().isoformat()
    n = 0
    px_cache: dict[str, float] = {}
    ops = []
    async for doc in ctx.db.paper.find({}, {"cash_inr": 1, "positions": 1, "earn": 1}):
        missing = [s for s in _syms(doc) if s not in px_cache]
        if missing:                                  # prices fetched once per coin, not once per member
            px_cache.update(await _prices_inr(missing))
        val = _value(doc, {s: {"price_inr": v} for s, v in px_cache.items()}, ctx.now)
        ops.append(UpdateOne({"_id": f"{doc['_id']}:{day}"},
                             {"$set": {"user_id": doc["_id"], "date": day, "value_inr": val}}, upsert=True))
        n += 1
        if len(ops) >= 1000:
            await _bulk(ctx.db.paper_history, ops)
            ops = []
    if ops:
        await _bulk(ctx.db.paper_history, ops)
    return {"snapshots": n}


async def _bulk(coll, ops) -> None:
    try:
        await coll.bulk_write(ops, ordered=False)
    except TypeError:                                # mongomock (tests) can't take pymongo's UpdateOne: one by one
        for o in ops:
            await coll.update_one(o._filter, o._doc, upsert=o._upsert)
