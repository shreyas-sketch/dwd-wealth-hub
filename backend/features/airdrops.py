"""Airdrop Finder (₹2,000 plan and up): the team's weekly list of live airdrops, each run through
Coin X-Ray, with the steps to join and a per-user checklist.

airdrops {_id, name, coin, chain, status live|ended, reward, cost, deadline, link, description,
          steps: [{id, text}], xray: {label, score}, created_at, updated_at,
          source "admin"|"auto", link_verified (the link is the coin's official website per CoinGecko),
          hidden (pulled by the automatic checks; never shown to members), sources [urls], checked_at}
Listings come from the team (Admin › Airdrops) and from the daily automatic finder (features/airdrop_auto.py).
airdrop_progress {_id: "<uid>:<airdrop_id>", user_id, airdrop_id, done_steps: [step ids]}

Matched to the member's risk level (Day 2, 5 Dec): every airdrop is low, medium or high risk (set by the team, or
read from its cost and steps), and the member's crypto plan decides which come first: Safe gets the free ones with
no wallet, Moderate adds the ones that need a wallet or network fees, Aggressive adds the ones where you put money
in. The rest stay listed in a "riskier" section, so nobody loses an airdrop.
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import plans
from core.deps import user_dep
from growth import events
from growth.clock import IST, utcnow
from state import db
from util import iso

router = APIRouter(tags=["airdrops"])


class StepIn(BaseModel):
    done: bool = True


class StepDef(BaseModel):
    id: Optional[str] = Field(None, max_length=20)
    text: str = Field(..., min_length=1, max_length=300)


class AirdropIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    coin: Optional[str] = Field(None, max_length=15)
    chain: Optional[str] = Field(None, max_length=30)
    status: str = Field("live", pattern="^(live|ended)$")
    reward: Optional[str] = Field(None, max_length=120)
    # What taking part costs (workshop Day 2 slide 21: "tasks, cost and the last date"), e.g. "Only network fees, about $1"
    cost: Optional[str] = Field(None, max_length=120)
    # low: free, no wallet (an exchange quiz) · medium: a wallet, a testnet or network fees · high: you put money in
    # (a deposit, staking, buying a token). Empty: read from the cost and steps.
    risk: Optional[str] = Field(None, pattern="^(low|medium|high)?$")
    deadline: Optional[str] = Field(None, max_length=10)          # YYYY-MM-DD (or empty)

    @field_validator("deadline")
    @classmethod
    def _date(cls, v):
        if v in (None, ""):
            return None
        try:
            return date.fromisoformat(v).isoformat()
        except ValueError:
            raise ValueError("Deadline must be a real date (YYYY-MM-DD).")
    link: Optional[str] = Field(None, max_length=300)
    description: Optional[str] = Field(None, max_length=800)
    steps: list[StepDef] = Field(default_factory=list, max_length=30)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def reconcile_steps(incoming: list[StepDef], old: list[dict]) -> list[dict]:
    """Give every step a stable id so members' ticks follow the step, not its position.

    1. An id the client sends is kept (the admin editor sends back the id of every step it loaded; a create may
       carry ids too). Only the first use of an id in one save counts; repeats are treated as id-less.
    2. A step without an id reuses the id of an old step with the same text that no other step claimed (covers a
       client that sends text only, e.g. a reordered paste).
    3. Anything else is a new step with a fresh id that never collides with an old or claimed id.
    QA 3 Nov: ids used to be assigned by position, so reordering moved every member's ticks."""
    old_ids = {s["id"] for s in old if s.get("id")}
    claimed: set[str] = {s.id for s in incoming if s.id}
    by_text: dict[str, list[str]] = {}
    for s in old:
        if s.get("id") and s["id"] not in claimed:
            by_text.setdefault(_norm(s.get("text", "")), []).append(s["id"])
    out, used = [], set()
    for s in incoming:
        sid = s.id if s.id and s.id not in used else None
        if sid is None:
            pool = by_text.get(_norm(s.text)) or []
            while pool and sid is None:
                cand = pool.pop(0)
                if cand not in used:
                    sid = cand
        if sid is None:
            sid = uuid.uuid4().hex[:8]
            while sid in used or sid in old_ids or sid in claimed:
                sid = uuid.uuid4().hex[:8]
        used.add(sid)
        out.append({"id": sid, "text": s.text.strip()})
    return out


RISK_FITS = {"safe": ("low",), "moderate": ("low", "medium"), "aggressive": ("low", "medium", "high")}
RISK_NAME = {"safe": "Safe", "moderate": "Moderate", "aggressive": "Aggressive"}
_HIGH = re.compile(r"\b(deposit\w*|stak(e|ed|ing)|lock(ed|ing)?\s+(up\s+)?(your\s+)?\w*\s*(tokens?|coins?|funds?)|buy(ing)?|purchas\w*|margin|futures|(trade|hold)\s+at\s+least)\b", re.I)
_MEDIUM = re.compile(r"\b(wallet|testnet|devnet|network fees?|gas|bridge|swap|faucet|sign|on-?chain|metamask|phantom|rabby)\b", re.I)
_NOT = re.compile(r"\b(no|without|never|not|don'?t|doesn'?t)\s+(\w+\s+){0,3}?(deposit\w*|stak\w*|buy\w*|purchas\w*|wallet)\b", re.I)


# Costs that mean real money, even if small: Safe plans never see these.
_PAID = re.compile(r"\b(fees?|gas|deposit\w*|buy\w*|purchas\w*|stak\w*|trad(e|es|ing)|volume|usdt|usdc|inr|rs)\b|[$₹]", re.I)


def no_money(a: dict) -> bool:
    """A wallet airdrop that never costs money (a testnet with free test tokens): the cost line starts "Free" and names
    no fee, gas, deposit, purchase, stake or trade. Safe plans see these after the no-wallet ones (user, 5 Dec)."""
    cost = (a.get("cost") or "").strip()
    return risk_of(a) == "medium" and cost.lower().startswith("free") and not _PAID.search(cost)


def risk_of(a: dict) -> str:
    """The team's setting, or read from what taking part needs: money in → high, a wallet → medium, else low."""
    if a.get("risk") in ("low", "medium", "high"):
        return a["risk"]
    text = " ".join([a.get("cost") or "", a.get("description") or ""] + [st.get("text", "") for st in a.get("steps") or []])
    text = _NOT.sub(" ", text)
    if _HIGH.search(text):
        return "high"
    if _MEDIUM.search(text) or "fee" in (a.get("cost") or "").lower():
        return "medium"
    return "low"


async def member_risk(uid: str) -> Optional[dict]:
    """The risk level of the plan the member uses: the one Paper Money follows, else their latest plan."""
    paper = await db().paper.find_one({"_id": uid}, {"plan_id": 1})
    plan = None
    if paper and paper.get("plan_id"):
        plan = await db().crypto_plans.find_one({"_id": paper["plan_id"], "user_id": uid}, {"risk": 1, "goal_name": 1})
    if not plan:
        plan = await db().crypto_plans.find_one({"user_id": uid}, {"risk": 1, "goal_name": 1},
                                                sort=[("updated_at", -1), ("created_at", -1)])
    if not plan:
        return None
    risk = plan.get("risk") if plan.get("risk") in RISK_FITS else "moderate"
    return {"risk": risk, "name": RISK_NAME[risk], "goal_name": plan.get("goal_name"), "levels": list(RISK_FITS[risk])}


def public(a: dict, done: Optional[list] = None) -> dict:
    return {"id": a["_id"], "name": a["name"], "coin": a.get("coin"), "chain": a.get("chain"), "status": a.get("status", "live"),
            "reward": a.get("reward"), "cost": a.get("cost"), "deadline": a.get("deadline"), "link": a.get("link"),
            "risk": risk_of(a), "no_money": no_money(a), "risk_set": a.get("risk") if a.get("risk") in ("low", "medium", "high") else None,
            "description": a.get("description"), "steps": a.get("steps") or [],
            "xray": a.get("xray"), "link_verified": bool(a.get("link_verified")), "source": a.get("source") or "admin",
            **({"done_steps": [i for i in done if i in {st["id"] for st in a.get("steps") or []}]} if done is not None else {}),
            "updated_at": iso(a.get("updated_at"))}


def member_item(a: dict, done: list, me: Optional[dict]) -> dict:
    """One airdrop as a member sees it: progress, ended after its last day (India time), and whether it fits their
    plan's risk. The listing and the step tick both use it, so ticking a step never drops "fits" (5 Dec: the tick
    answer had no "fits", so the card jumped into the folded "Riskier than your plan" section and seemed to vanish)."""
    a = dict(a)
    today = utcnow().astimezone(IST).date().isoformat()
    # Past its last day (India time) it is over, even if nobody marked it: the daily finder only ends its own
    # listings, so a team listing stayed "Live" next to "Ended <date>" and sorted to the top (Day 2 QA, 5 Dec).
    if a.get("status", "live") == "live" and a.get("deadline") and str(a["deadline"])[:10] < today:
        a["status"] = "ended"
    levels = set(me["levels"]) if me else {"low", "medium", "high"}
    safe = bool(me and me["risk"] == "safe")
    return {**public(a, done), "fits": risk_of(a) in levels or (safe and no_money(a))}


@router.get("/airdrops")
async def listing(user: dict = Depends(user_dep())):
    await plans.require(db(), user, "airdrops")
    uid = str(user["_id"])
    prog = {p["airdrop_id"]: p.get("done_steps", []) async for p in db().airdrop_progress.find({"user_id": uid})}
    rows = [a async for a in db().airdrops.find({"hidden": {"$ne": True}}).sort([("status", -1), ("deadline", 1)])]
    # Past its last day (India time) it is over, even if nobody marked it: the daily finder only ends its own
    # listings, so a team listing stayed "Live" next to "Ended <date>" and sorted to the top (Day 2 QA, 5 Dec).
    me = await member_risk(uid)
    rank = {"low": 0, "medium": 1, "high": 2}
    items = [member_item(a, prog.get(a["_id"], []), me) for a in rows]
    # Live and matched first; within that, an Aggressive plan sees the bigger opportunities first, a Safe one the
    # free ones; then the soonest last day.
    flip = -1 if me and me["risk"] == "aggressive" else 1
    items.sort(key=lambda x: (x["status"] != "live", not x["fits"], flip * rank[x["risk"]], x.get("deadline") or "9999"))
    return {"items": items, "plan_risk": me, "scan": await scan_info()}


async def scan_info() -> dict:
    """When the automatic Airdrop Finder last looked and looks next, so members know new ones appear daily (5 Dec)."""
    from jobs.registry import JOBS, next_slot
    sched = JOBS["airdrops_auto"][1]
    last = await db().job_runs.find_one({"name": "airdrops_auto"}, sort=[("at", -1)])
    return {"next_at": iso(next_slot(sched, utcnow())), "last_at": iso(last["at"]) if last else None,
            "daily_at": f"{sched[1]:02d}:{sched[2]:02d}" if sched[0] == "daily" else None}


@router.post("/airdrops/{airdrop_id}/steps/{step_id}")
async def tick(airdrop_id: str, step_id: str, body: StepIn, user: dict = Depends(user_dep())):
    await plans.require(db(), user, "airdrops")
    a = await db().airdrops.find_one({"_id": airdrop_id, "hidden": {"$ne": True}})
    if not a or step_id not in {s["id"] for s in a.get("steps") or []}:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "Step not found."})
    uid = str(user["_id"])
    op = "$addToSet" if body.done else "$pull"
    await db().airdrop_progress.update_one({"_id": f"{uid}:{airdrop_id}"},
                                           {op: {"done_steps": step_id}, "$set": {"user_id": uid, "airdrop_id": airdrop_id}},
                                           upsert=True)
    await events.track(db(), "airdrop_step", user_id=uid, props={"airdrop": airdrop_id})
    p = await db().airdrop_progress.find_one({"_id": f"{uid}:{airdrop_id}"})
    return member_item(a, p.get("done_steps", []), await member_risk(uid))


# ---------------------------------------------------------------- admin helpers ----
async def save(body: AirdropIn, airdrop_id: Optional[str] = None, *, auto: Optional[dict] = None) -> dict:
    """auto: set by the automatic finder only, {link_verified, sources, checked_at}. A verified official link is
    not run through the link X-Ray (an official claim page has words like "airdrop" or "claim" in it, which the
    link rules rightly treat as bait on unknown sites); the coin is still X-Rayed."""
    from features.xray import run_xray
    now = utcnow()
    existing = await db().airdrops.find_one({"_id": airdrop_id}) if airdrop_id else None
    if airdrop_id and not existing:
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "Airdrop not found."})
    steps = reconcile_steps(body.steps, (existing or {}).get("steps") or [])
    doc = {**body.model_dump(exclude={"steps"}), "steps": steps, "updated_at": now}
    if auto is not None:
        doc.update(source="auto", link_verified=bool(auto.get("link_verified")), sources=list(auto.get("sources") or [])[:10],
                   checked_at=auto.get("checked_at") or now, hidden=False)
    else:
        # Saved from Admin › Airdrops (new, or an edit of an automatic one): the team owns it from now on, so the
        # automatic finder leaves it alone and its link is X-Rayed like any other.
        doc.update(source="admin", link_verified=False)
    if doc.get("coin"):
        doc["coin"] = doc["coin"].upper()
    # Check the coin AND the link; show the riskier answer (a real coin behind a fake claim page is still a scam).
    checks = []
    for target in (doc.get("coin"), None if doc.get("link_verified") else doc.get("link")):
        if target:
            try:
                x = await run_xray(target)
                checks.append({"label": x["label"], "score": x["score"]})
            except Exception:  # noqa: BLE001 — an unreachable data source shouldn't block saving
                pass
    doc["xray"] = max(checks, key=lambda c: c["score"]) if checks else None
    if airdrop_id:
        res = await db().airdrops.update_one({"_id": airdrop_id}, {"$set": doc})
        if not res.matched_count:
            raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "Airdrop not found."})
        # Ticks on steps the admin removed are dropped, so a later step can't inherit them.
        await db().airdrop_progress.update_many({"airdrop_id": airdrop_id},
                                                {"$pull": {"done_steps": {"$nin": [st["id"] for st in steps]}}})
        await _hide_auto_repeats(doc, airdrop_id)
        return public(await db().airdrops.find_one({"_id": airdrop_id}))
    doc.update(_id=uuid.uuid4().hex[:12], created_at=now)
    await db().airdrops.insert_one(doc)
    await _hide_auto_repeats(doc, doc["_id"])
    return public(doc)


async def _hide_auto_repeats(doc: dict, keep_id: str) -> None:
    """A live listing saved by the team replaces any automatic listing of the same coin, so members never see the
    activity twice (QA 1 Dec: the team adding ASTER by hand next to the finder's ASTER showed both until the next
    deploy's clean-up). Hidden, not deleted."""
    if doc.get("source") != "admin" or doc.get("status") != "live" or not doc.get("coin"):
        return
    await db().airdrops.update_many({"coin": doc["coin"], "source": "auto", "hidden": {"$ne": True}, "_id": {"$ne": keep_id}},
                                    {"$set": {"hidden": True, "duplicate_of": keep_id,
                                              "pulled_reason": f"duplicate of {doc.get('name')}"}})
