"""Deeper token checks for Coin X-Ray, next to the contract scan in xray.py: a simulated buy and sell, the trading pool
(money in it, buys and sells, age, whether it is locked) and what the owner can still do.

Each source is optional. If one is slow, down or doesn't know the token, its part is left empty and the rest still
answers. Source names never reach the member: the fields and the wording are ours.

Rules of thumb, from real answers for PEPE, SHIB, SAND, CAKE, JUP, BONK and tokens a day old (27 Dec):
- A clean result adds a fact, never a green flag. Green flags lower the risk score, and a scammer can lock a pool too.
- Pool warnings are only for tokens no price tracker ranks. Big coins trade on exchanges, and their pools aren't "locked".
- Powers of an owner who gave up ownership don't count (PEPE's code can block wallets, but nobody can use that).
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Optional

from core.http import CircuitBreaker, shared_client
from core.vendors import vendor_mode

log = logging.getLogger("features.token_checks")

TIMEOUT_S = 5
BURN_WALLETS = {"0x000000000000000000000000000000000000dead", "0x0000000000000000000000000000000000000000",
                "0xdead000000000000000042069420694206942069", "1nc1nerator11111111111111111111111111111111"}
# Pool data chain name → chain id used by the scans ("solana" stays as it is).
POOL_CHAINS = {"ethereum": "1", "bsc": "56", "base": "8453", "polygon": "137", "arbitrum": "42161", "solana": "solana"}
BACKUP_CHAINS = {"1": "eth", "56": "bsc", "8453": "base", "137": "polygon_pos", "42161": "arbitrum", "solana": "solana"}
SELL_TEST_CHAINS = {"1", "56", "8453"}
POOL_RETRY_S = 1.0
BREAKERS = {n: CircuitBreaker(threshold=5, cool_s=60, name=n)
            for n in ("dexscreener", "geckoterminal", "honeypotis", "rugcheck")}

SELL_FAILED = "A test sell failed"
BLOCKED = "Contract can block selling (honeypot)"


def _flag(title: str, detail: str, severity: str) -> dict:
    return {"title": title, "detail": detail, "severity": severity}


def _num(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


async def _get(source: str, url: str, params: Optional[dict] = None) -> Optional[dict]:
    """JSON object from one source, {} when it answered but doesn't know the token, None when it didn't answer.
    A source that keeps failing is skipped for a minute."""
    br = BREAKERS[source]
    if br.open:
        return None
    try:
        r = await shared_client().get(url, params=params, timeout=TIMEOUT_S)
        if r.status_code in (400, 404):              # it answered: it doesn't know this token
            br.success()
            return {}
        r.raise_for_status()
        d = r.json()
        br.success()
        return d if isinstance(d, dict) else None
    except Exception as e:  # noqa: BLE001 — optional data
        br.failure()
        log.info("%s failed: %s", source, type(e).__name__)
        return None


def _fake_rng(contract: str):
    from market.fake import _rng
    return _rng("token_checks", contract.lower())


# ------------------------------------------------------------------ trading pool ----
def read_pools(d: Optional[dict], contract: str, chain_id: Optional[str] = None, now: Optional[float] = None) -> dict:
    """{chain_id, liquidity_usd, buys_24h, sells_24h, pool_age_days} over the token's own pools on one chain.

    The same address can exist on a copy chain (PulseChain copies Ethereum), and a pool can hold the token as the other
    side, so only pools of this token count. Without a known chain, the chain with the most money in it is used."""
    by: dict[str, list[dict]] = {}
    for p in (d or {}).get("pairs") or []:
        cid = POOL_CHAINS.get(p.get("chainId") or "")
        if cid and ((p.get("baseToken") or {}).get("address") or "").lower() == contract.lower():
            by.setdefault(cid, []).append(p)
    money = lambda ps: sum(_num((p.get("liquidity") or {}).get("usd")) or 0 for p in ps)      # noqa: E731
    if chain_id is None and by:
        chain_id = max(by, key=lambda c: money(by[c]))
    ps = by.get(chain_id or "")
    if not ps:
        return {}
    known = [p for p in ps if _num((p.get("liquidity") or {}).get("usd")) is not None]
    tx = [(p.get("txns") or {}).get("h24") or {} for p in ps]
    born = [p["pairCreatedAt"] / 1000 for p in ps if p.get("pairCreatedAt")]
    return {"chain_id": chain_id, "liquidity_usd": round(money(known)) if known else None,
            "buys_24h": sum(int(t.get("buys") or 0) for t in tx), "sells_24h": sum(int(t.get("sells") or 0) for t in tx),
            "pool_age_days": max(0, int(((now or time.time()) - min(born)) // 86400)) if born else None}


async def pools(contract: str, chain_id: Optional[str]) -> dict:
    """The token's trading pools, {} when it has none we can see, {"pool_failed": True} when the source didn't answer."""
    mode = vendor_mode("dexscreener")
    if mode == "off":
        return {}
    if mode == "fake":
        r = _fake_rng(contract)
        buys = r.randint(80, 900)
        return {"chain_id": chain_id, "liquidity_usd": r.randint(60_000, 900_000), "buys_24h": buys,
                "sells_24h": int(buys * r.uniform(0.6, 1.1)), "pool_age_days": r.randint(100, 900)}
    d = await _get("dexscreener", f"https://api.dexscreener.com/latest/dex/tokens/{contract}")
    return {"pool_failed": True} if d is None else read_pools(d, contract, chain_id)


def read_backup_pools(d: dict, contract: str, chain_id: str, now: Optional[float] = None) -> dict:
    """The backup source's pools, turned into the main source's shape so both are read by the same rules."""
    chain = next(k for k, v in POOL_CHAINS.items() if v == chain_id)
    pairs = []
    for p in d.get("data") or []:
        a = p.get("attributes") or {}
        base = (((p.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id") or ""
        try:
            born = datetime.fromisoformat(str(a.get("pool_created_at")).replace("Z", "+00:00")).timestamp() * 1000
        except ValueError:
            born = None
        pairs.append({"chainId": chain, "baseToken": {"address": base.rpartition("_")[2]}, "pairCreatedAt": born,
                      "liquidity": {"usd": a.get("reserve_in_usd")}, "txns": a.get("transactions")})
    return read_pools({"pairs": pairs}, contract, chain_id, now)


async def finish_pools(first: dict, contract: str, chain_id: Optional[str]) -> dict:
    """`first`, or a second try when it failed. The free sources limit calls per internet address, and our host shares
    its address with other apps, so the main one can refuse us at any time (28 Dec): ask the backup, then the main one
    once more. The contract scan lists pools too, but its sizes are far too low for small tokens (often half, or zero)."""
    if not first.get("pool_failed"):
        return first
    net = BACKUP_CHAINS.get(chain_id or "")
    if net and vendor_mode("geckoterminal") == "live":
        d = await _get("geckoterminal", f"https://api.geckoterminal.com/api/v2/networks/{net}/tokens/{contract}/pools")
        if d is not None:
            return read_backup_pools(d, contract, chain_id)
    await asyncio.sleep(POOL_RETRY_S)
    return await pools(contract, chain_id)


# ------------------------------------------------------------------ simulated buy and sell ----
def read_sell_test(d: Optional[dict]) -> dict:
    """{sell_test: "passed"|"failed", buy_tax_pct, sell_tax_pct, wallets_tested, wallets_failed, code_public}"""
    out: dict = {}
    if not d:
        return out
    if d.get("simulationSuccess") and isinstance(d.get("honeypotResult"), dict):
        out["sell_test"] = "failed" if d["honeypotResult"].get("isHoneypot") else "passed"
        sim = d.get("simulationResult") or {}
        out["buy_tax_pct"], out["sell_tax_pct"] = _num(sim.get("buyTax")), _num(sim.get("sellTax"))
    h = d.get("holderAnalysis") or {}
    if _num(h.get("holders")):
        out["wallets_tested"], out["wallets_failed"] = int(_num(h["holders"])), int(_num(h.get("failed")) or 0)
    if "openSource" in (d.get("contractCode") or {}):
        out["code_public"] = bool(d["contractCode"]["openSource"])
    return out


async def sell_test(contract: str, chain_id: Optional[str], fake_blocked: bool = False) -> dict:
    if chain_id not in SELL_TEST_CHAINS:
        return {}
    mode = vendor_mode("honeypotis")
    if mode == "off":
        return {}
    if mode == "fake":
        return {"sell_test": "failed" if fake_blocked else "passed", "buy_tax_pct": 0.0, "sell_tax_pct": 0.0}
    return read_sell_test(await _get("honeypotis", "https://api.honeypot.is/v2/IsHoneypot",
                                     {"address": contract, "chainID": chain_id}))


# ------------------------------------------------------------------ Solana report ----
def read_solana(d: Optional[dict]) -> dict:
    """{pool_locked_pct, copycat, bad_creator}. Its other warnings repeat what the contract scan already says."""
    if not d:
        return {}
    names = {str(r.get("name") or "").lower() for r in d.get("risks") or []}
    pct = _num(d.get("lpLockedPct"))
    return {"pool_locked_pct": round(min(100.0, max(0.0, pct))) if pct is not None else None,
            "copycat": any("copycat" in n for n in names),
            "bad_creator": any("creator history" in n and "rug" in n for n in names)}


async def solana_report(contract: str) -> dict:
    mode = vendor_mode("rugcheck")
    if mode == "off":
        return {}
    if mode == "fake":
        return {"pool_locked_pct": _fake_rng(contract).randint(60, 100), "copycat": False, "bad_creator": False}
    return read_solana(await _get("rugcheck", f"https://api.rugcheck.xyz/v1/tokens/{contract}/report/summary"))


# ------------------------------------------------------------------ what the owner can do (from the contract scan) ----
_EVM_POWERS = (("transfer_pausable", "pause trading"), ("is_blacklisted", "block wallets"),
               ("slippage_modifiable", "raise the trading tax"), ("is_mintable", "print more tokens"),
               ("owner_change_balance", "change balances"))
_SOL_POWERS = (("freezable", "freeze wallets"), ("mintable", "print more tokens"),
               ("balance_mutable_authority", "change balances"))


def owner_facts(d: dict, contract: str) -> dict:
    """{owner: "none"|"active"|"hidden"|None, owner_powers: [..], pool_locked_pct}. None = the scan couldn't tell."""
    on = lambda k: str((d.get(k) or {}).get("status") if isinstance(d.get(k), dict) else d.get(k)) == "1"   # noqa: E731
    if isinstance(d.get("mintable"), dict) or isinstance(d.get("freezable"), dict):                 # Solana
        powers = [w for k, w in _SOL_POWERS if on(k)]
        return {"owner": "active" if powers else "none", "owner_powers": powers}
    out: dict = {"owner": None, "owner_powers": []}
    addr = d.get("owner_address")
    if on("hidden_owner") or on("can_take_back_ownership"):
        out["owner"] = "hidden"
    elif addr and str(addr).lower() not in BURN_WALLETS:
        out["owner"] = "active"
    elif str(d.get("is_open_source")) == "1" and str(d.get("hidden_owner")) == "0" and not on("is_proxy") and addr != "":
        out["owner"] = "none"
    if out["owner"] in ("active", "hidden"):
        out["owner_powers"] = [w for k, w in _EVM_POWERS if on(k)]
    lp = [h for h in d.get("lp_holders") or [] if _num(h.get("percent")) is not None]
    if lp:
        # Pool shares that are burned, in a locker, or sent to the token's own contract (PEPE) can't be taken out.
        safe = BURN_WALLETS | {contract.lower()}
        out["pool_locked_pct"] = round(min(100.0, 100 * sum(
            float(h["percent"]) for h in lp if h.get("is_locked") or str(h.get("address") or "").lower() in safe)))
    return out


# ------------------------------------------------------------------ rules ----
def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _money(v: float) -> str:
    return f"${v / 1000:,.0f}K" if v >= 1000 else f"${v:,.0f}"


def apply(red: list[dict], green: list[str], f: dict, *, ranked: bool, has_age: bool) -> None:
    """Add flags for what the deeper checks found, and settle `can_sell`. `f` holds every fact gathered so far."""
    venues = f.get("traded_on") or []
    # The scan's holder list lags for new tokens ("4 wallets" while the sell test had tried 1,400; "0" with 144 buys).
    held, tested = f.get("holders"), f.get("wallets_tested") or 0
    if held is not None and (held == 0 or (tested >= 100 and tested > 2 * held)):
        f["holders"], f["top10_pct"] = (tested or None), None
        red[:] = [x for x in red if not x["title"].startswith(("Only ", "Top 10 wallets"))]
        green[:] = [g for g in green if not g.startswith("Spread out")]
    titles = {x["title"] for x in red}
    test = f.get("sell_test")
    if not venues:                                    # on a big exchange you can sell there, whatever a pool test says
        if test == "failed":
            f["can_sell"] = False
            green[:] = [g for g in green if not g.startswith("You can sell it")]
            if BLOCKED in titles:                     # two independent checks agree: that alone is a likely scam
                next(x for x in red if x["title"] == BLOCKED)["decisive"] = True
            else:
                red.append(_flag(SELL_FAILED, "We simulated buying this token and selling it again, and the sell didn't go "
                                 "through. You may not be able to get your money out.", "high"))
        elif test == "passed" and f.get("can_sell") is None:
            f["can_sell"] = True
        tax = f.get("sell_tax_pct")
        if test == "passed" and tax is not None and tax >= 50:
            f["can_sell"] = False
            green[:] = [g for g in green if not g.startswith("You can sell it")]
            red[:] = [x for x in red if not x["title"].startswith("High sell tax")]
            red.append(_flag(f"Selling costs {tax:.0f}% of your money", "The token takes most of what you sell. That "
                             "works like a block on selling.", "high"))
        elif test == "passed" and tax is not None and tax > 10 and not any(t.startswith("High sell tax") for t in titles):
            red.append(_flag(f"High sell tax ({tax:.0f}%)", "A big cut is taken on every trade.", "medium"))
        n, bad = f.get("wallets_tested") or 0, f.get("wallets_failed") or 0
        if n >= 50 and bad / n >= 0.1:
            red.append(_flag(f"{bad / n * 100:.0f}% of the wallets we tested can't sell",
                             "Some holders are blocked from selling. You could be next.", "high"))
        if f.get("owner") == "hidden":
            red.append(_flag("The real owner is hidden", "The code lets someone keep or take back control after saying "
                             "they gave it up.", "high"))
        elif [p for p in f.get("owner_powers") or [] if p in ("pause trading", "block wallets", "raise the trading tax")]:
            red.append(_flag("The owner can still change the rules", f"They can {_and(f['owner_powers'])} at any time.", "medium"))
        if f.get("code_public") is False and "Code is hidden" not in titles:
            red.append(_flag("Code is hidden", "The token's code isn't published, so nobody can check what it does.", "medium"))
    if f.pop("copycat", False) and not ranked:
        red.append(_flag("Copies another coin's name", "It uses the name of a better-known coin. Check the contract "
                         "address on the real project's site.", "high"))
    if f.pop("bad_creator", False) and not venues:
        red.append(_flag("Its creator's earlier tokens collapsed", "The same wallet made tokens that went to zero before.", "high"))
    if ranked or venues:
        f.pop("pool_failed", None)                    # not needed to judge such a coin
        f.pop("pool_locked_pct", None)                # doesn't mean anything for a coin with many pools and exchanges
        return
    liq, buys, sells = f.get("liquidity_usd"), f.get("buys_24h") or 0, f.get("sells_24h") or 0
    if liq is not None and liq < 10_000:
        red.append(_flag(f"Almost no money in its trading pool ({_money(liq)})",
                         "Selling even a small amount can crash the price.", "high"))
    elif liq is not None and liq < 50_000:
        red.append(_flag(f"Small trading pool ({_money(liq)})", "A few sellers can crash the price.", "low"))
    if buys >= 50 and sells < buys * 0.02:
        red.append(_flag("Almost nobody has sold it", f"{buys:,} buys but only {sells:,} sells in 24 hours. That often "
                         "means people can't sell.", "high"))
    locked = f.get("pool_locked_pct")
    if locked is not None and locked < 50:
        red.append(_flag("We found no lock on its trading pool", "Whoever owns the pool can take the money out, and the "
                         "price drops to zero. This is called a rug pull.", "medium"))
    age = f.get("pool_age_days")
    if age is not None and age < 90 and not has_age:
        how = "less than a day old" if age < 1 else f"{age} day{'' if age == 1 else 's'} old"
        red.append(_flag(f"{'Brand new' if age < 30 else 'New coin'} ({how})",
                         "Most new tokens lose most of their value in the first months.", "medium"))


async def gather(contract: str, chain_id: Optional[str], scan) -> tuple[list[dict], list[str], Optional[dict], dict]:
    """Run the contract scan and the deeper checks side by side. `scan(chain_id)` is xray's contract scan.
    With no known chain, the pool lookup goes first and tells the others where the token lives."""
    pool_task = asyncio.ensure_future(pools(contract, chain_id))

    async def pool_data():
        return await finish_pools(await pool_task, contract, chain_id)
    try:
        if chain_id is None:
            chain_id = (await pool_task).get("chain_id")
        fake_blocked = False
        if vendor_mode("honeypotis") == "fake" and chain_id in SELL_TEST_CHAINS:
            from features.xray import _fake_goplus
            fake_blocked = _fake_goplus(contract)["is_honeypot"] == "1"
        found = None
        if chain_id is None:                          # it doesn't trade anywhere we can see: the scan finds its chain
            found = await scan(None)
            chain_id = (found[2] or {}).get("chain_id")
        (red, green, facts), pool, sell, sol = await asyncio.gather(
            asyncio.sleep(0, found) if found else scan(chain_id), pool_data(), sell_test(contract, chain_id, fake_blocked),
            solana_report(contract) if chain_id == "solana" else asyncio.sleep(0, {}))
    finally:
        if not pool_task.done():
            pool_task.cancel()
    if facts:
        facts.pop("chain_id", None)
    return red, green, facts, {**{k: v for k, v in pool.items() if k != "chain_id"}, **sell, **sol}
