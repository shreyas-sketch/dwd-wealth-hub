"""P2P Rates: only offers that take the member's amount, cheapest first, and no reuse between different amounts."""
from conftest import run

from features import p2p


def _o(price, lo, hi):
    return {"merchant": "m", "price": price, "min_inr": lo, "max_inr": hi, "completion_pct": 99, "orders": 900, "payment": [], "safety": "high"}


def test_offers_that_do_not_take_the_amount_are_left_out():
    v = p2p._venue("binance", [_o(92, 500, 50000), _o(91, 5500, 50000), _o(91.5, 100, 0), _o(90, 100, 4000)], 5000)
    assert [o["price"] for o in v["offers"]] == [91.5, 92] and v["best_price"] == 91.5
    assert p2p._venue("binance", [_o(90, 100, 4000)], 5000) is None


def test_two_amounts_in_the_same_thousand_are_looked_up_separately(monkeypatch):
    asked = []

    async def venue(amount, _c):
        asked.append(amount)
        return p2p._venue("binance", [_o(91, 100, 50000)], amount)

    async def none(_a, _c):
        return None
    monkeypatch.setattr(p2p, "vendor_mode", lambda _k: "live")
    monkeypatch.setattr(p2p, "_binance", venue)
    monkeypatch.setattr(p2p, "_kucoin", none)
    p2p._cache.clear()
    for a in (5000, 5900, 5000):
        run(p2p.rates(a))
    assert asked == [5000, 5900]
