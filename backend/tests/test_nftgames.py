"""NFT & Game Finder (features/nftgames.py). No network: sample market, sample Magic Eden, or a mocked HTTP client."""
import httpx
import pytest

from conftest import qa_login, run

from features import nftgames
from growth.clock import utcnow
from jobs.registry import JOBS, Ctx

GAME = {"name": "Test Farm", "chain": "Ronin", "genre": "Farming", "platforms": ["browser", "phone"],
        "start_cost": "free", "cost_note": "Free to play", "earn": "Finish tasks", "coin": "pixel",
        "link": "https://www.pixels.xyz", "steps": [{"text": "Create an account"}, {"text": "Make a new wallet"}]}


def _mock(routes):
    seen = []

    def handler(req: httpx.Request):
        seen.append(str(req.url))
        for frag, (code, body) in routes.items():
            if frag in str(req.url):
                return httpx.Response(code, json=body)
        return httpx.Response(404, json={})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), seen


@pytest.fixture
def live_magic_eden(monkeypatch):
    """Magic Eden set to live, answering from a mocked HTTP client. Yields a function that installs the routes."""
    from features import nftgames
    monkeypatch.setenv("MAGICEDEN_MODE", "live")
    nftgames.ME_BUCKET.reset()

    def install(routes):
        client, seen = _mock(routes)
        monkeypatch.setattr(nftgames, "_client", client)
        return seen
    return install


def test_plan_gate_and_catalogue(seeded_client):
    c = seeded_client
    qa_login(c, plan="free")
    for path in ("/api/nftgames/games", "/api/nftgames/nfts"):
        r = c.get(path)
        assert r.status_code == 403 and r.json()["detail"]["plan_needed"] == "lite", path
    assert c.post("/api/nftgames/games/x/steps/y", json={"done": True}).status_code == 403
    qa_login(c, plan="lite")
    assert c.get("/api/nftgames/games").status_code == 200 and c.get("/api/nftgames/nfts").status_code == 200
    lite = next(p for p in c.get("/api/plans/catalog").json()["plans"] if p["id"] == "lite")
    assert "NFT & Game Finder" in lite["features"]
    assert c.get("/api/auth/me").json()["plan"]["features"]["nftgames"] is True


def test_games_tab_prices_xray_and_gaming_coins(seeded_client):
    c = seeded_client
    qa_login(c, plan="lite")
    d = c.get("/api/nftgames/games").json()
    assert [g["name"] for g in d["items"]] == [g["name"] for g in nftgames.STARTER_GAMES]
    px = d["items"][0]
    assert px["chain"] == "Ronin" and px["platforms"] == ["computer", "browser"] and px["start_cost"] == "free"
    # the game coin's live price in rupees = dollars × today's rate
    assert px["price"]["inr"] == pytest.approx(px["price"]["usd"] * d["usd_inr"], rel=0.02)
    # pixels.xyz is PIXEL's own site, so it is "verified" and not run through the link rules (.xyz would be flagged)
    assert px["link_verified"] is True and px["xray_site"] is None
    assert px["xray_coin"]["label"] in ("safe", "risky") and px["xray"] == px["xray_coin"]
    assert len(px["steps"]) == 5 and px["done_steps"] == []
    t = d["game_tokens"]                                   # no plan yet: the Moderate mix
    assert t["plan_risk"] is None and t["risk"] == "moderate" and len(t["items"]) == 8
    assert all(x["inr"] and x["usd"] and x["venues"] for x in t["items"])
    assert "RON" not in {x["symbol"] for x in t["items"]}  # Ronin: on neither exchange in the sample
    assert any("seed phrase" in t for t in d["tips"])


def test_steps_tick_follow_the_step_and_stay_per_member(seeded_client):
    c = seeded_client
    qa_login(c, role="admin")
    g = c.post("/api/admin/games", json=GAME).json()
    s1, s2 = (s["id"] for s in g["steps"])
    qa_login(c, plan="lite")
    r = c.post(f"/api/nftgames/games/{g['id']}/steps/{s2}", json={"done": True}).json()
    assert r["done_steps"] == [s2] and r["price"]["inr"]
    assert c.post(f"/api/nftgames/games/{g['id']}/steps/nope", json={"done": True}).status_code == 404
    # the team reorders the steps and removes the first: the tick stays on "Make a new wallet"
    qa_login(c, role="admin")
    c.put(f"/api/admin/games/{g['id']}", json={**GAME, "steps": [{"id": s2, "text": "Make a new wallet"}, {"text": "Play"}]})
    qa_login(c, plan="lite")
    mine = next(x for x in c.get("/api/nftgames/games").json()["items"] if x["id"] == g["id"])
    assert mine["done_steps"] == [s2] and [s["text"] for s in mine["steps"]] == ["Make a new wallet", "Play"]
    assert c.post(f"/api/nftgames/games/{g['id']}/steps/{s1}", json={"done": True}).status_code == 404
    assert c.post(f"/api/nftgames/games/{g['id']}/steps/{s2}", json={"done": False}).json()["done_steps"] == []
    # another member starts with nothing ticked
    qa_login(c, plan="pro")
    assert next(x for x in c.get("/api/nftgames/games").json()["items"] if x["id"] == g["id"])["done_steps"] == []


def test_nfts_tab_floors_in_sol_and_rupees(seeded_client):
    c = seeded_client
    qa_login(c, role="admin")
    c.post("/api/admin/nft-collections", json={"name": "Typed ETH", "chain": "Ethereum", "marketplace": "opensea",
                                               "link": "https://opensea.io/collection/x", "floor": 0.5, "floor_unit": "eth"})
    qa_login(c, plan="lite")
    d = c.get("/api/nftgames/nfts").json()
    assert d["magic_eden"] == "fake" and len(d["items"]) == len(nftgames.STARTER_COLLECTIONS) + 1
    lads = next(x for x in d["items"] if x["name"] == "Mad Lads")
    assert lads["floor"]["source"] == "magiceden" and lads["floor"]["unit"] == "SOL" and lads["floor"]["listed"]
    assert lads["link"] == "https://magiceden.io/marketplace/mad_lads" and lads["xray"]["label"] == "safe"
    eth = next(x for x in d["items"] if x["name"] == "Typed ETH")
    assert eth["floor"]["source"] == "team" and eth["floor"]["amount"] == 0.5 and eth["floor"]["unit"] == "ETH"
    import market
    eth_usd = run(market.price("ETH"))
    assert eth["floor"]["inr"] == pytest.approx(0.5 * eth_usd * d["usd_inr"], rel=0.02)
    land = next(x for x in d["items"] if x["name"] == "Pixels Farm Land")
    assert land["floor"] is None and land["marketplace_name"] == "OpenSea"      # no live floor, none typed in
    assert d["trending"] and all(t["floor_inr"] and t["link"].startswith("https://magiceden.io/marketplace/") for t in d["trending"])
    assert any("free mint" in t for t in d["tips"])


def test_magic_eden_off_keeps_the_teams_lists(seeded_client, monkeypatch):
    c = seeded_client
    qa_login(c, role="admin")
    lads = next(x for x in c.get("/api/admin/nft-collections").json()["items"] if x["name"] == "Mad Lads")
    body = {k: lads[k] for k in ("name", "chain", "marketplace", "me_symbol", "link", "holders_get", "risk_note", "description")}
    c.put(f"/api/admin/nft-collections/{lads['id']}", json={**body, "floor": 9.3, "floor_unit": "SOL"})
    assert any(f["key"] == "NFT_MAGICEDEN" for f in c.get("/api/admin/flags").json()["items"])
    c.post("/api/admin/flags", json={"key": "NFT_MAGICEDEN", "on": False})
    d = c.get("/api/nftgames/nfts").json()
    assert d["magic_eden"] == "off" and d["trending"] == [] and len(d["items"]) == len(nftgames.STARTER_COLLECTIONS)
    mine = next(x for x in d["items"] if x["name"] == "Mad Lads")
    assert mine["floor"]["source"] == "team" and mine["floor"]["amount"] == 9.3 and mine["floor"]["inr"]
    # the vendor setting switches it off as well
    c.post("/api/admin/flags", json={"key": "NFT_MAGICEDEN", "on": True})
    monkeypatch.setenv("MAGICEDEN_MODE", "off")
    assert c.get("/api/nftgames/nfts").json()["magic_eden"] == "off"
    assert "magiceden" in {v["name"] for v in c.get("/api/admin/vendors").json()["vendors"]}


def test_live_magic_eden_shapes(seeded_client, live_magic_eden):
    """The answers Magic Eden gave on 5 Dec 2026: stats in lamports, and an empty popular list."""
    seen = live_magic_eden({
        "/collections/mad_lads/stats": (200, {"symbol": "mad_lads", "floorPrice": 9299000000, "listedCount": 159,
                                              "avgPrice24hr": 10314085714.285713, "volume7d": 444255560007}),
        "/collections/claynosaurz/stats": (200, {"symbol": "claynosaurz", "floorPrice": 0, "listedCount": 0}),
        "/marketplace/popular_collections": (200, []),
    })
    c = seeded_client
    qa_login(c, plan="lite")
    d = c.get("/api/nftgames/nfts").json()
    assert d["magic_eden"] == "live" and d["trending"] == []
    by = {x["name"]: x for x in d["items"]}
    assert by["Mad Lads"]["floor"]["amount"] == 9.3 and by["Mad Lads"]["floor"]["listed"] == 159
    assert by["Mad Lads"]["floor"]["volume_7d"] == 444.3 and by["Mad Lads"]["floor"]["inr"] > 0
    assert by["Claynosaurz"]["floor"] is None                        # no floor sent
    assert by["Solana Monkey Business"]["floor"] is None             # Magic Eden answered 404: the page still loads
    n = len(seen)
    c.get("/api/nftgames/nfts")
    assert len([u for u in seen[n:] if "mad_lads" in u]) == 0        # cached for 10 minutes


def test_live_trending_rows_and_bad_rows(live_magic_eden):
    from features import nftgames
    live_magic_eden({"/marketplace/popular_collections": (200, [
        {"symbol": "mad_lads", "name": "Mad Lads", "floorPrice": 9299000000},
        {"symbol": "../../etc", "name": "Bad symbol", "floorPrice": 1000000000},
        {"symbol": "no_floor", "name": "No floor"}, "junk"])})
    rows = run(nftgames.trending())
    assert rows == [{"symbol": "mad_lads", "name": "Mad Lads", "floor_sol": 9.3,
                     "link": "https://magiceden.io/marketplace/mad_lads"}]


def test_admin_checks_links_and_input(client):
    c = client
    qa_login(c, plan="lite")
    assert c.get("/api/admin/games").status_code == 403 and c.post("/api/admin/nftgames/starter").status_code == 403
    qa_login(c, role="admin")
    fake = c.post("/api/admin/nft-collections", json={"name": "Free mint", "marketplace": "magiceden",
                                                      "link": "https://magiceden-claim.xyz/mint"}).json()
    assert fake["xray"]["label"] == "likely_scam"
    real = c.post("/api/admin/nft-collections", json={"name": "On Tensor", "marketplace": "tensor",
                                                      "link": "https://www.tensor.trade/trade/x"}).json()
    assert real["xray"]["label"] == "safe"
    g = c.post("/api/admin/games", json={**GAME, "link": "https://pixels-airdrop-claim.xyz"}).json()
    assert g["link_verified"] is False and g["xray_site"]["label"] != "safe" and g["xray"] == g["xray_site"]
    assert g["coin"] == "PIXEL" and g["platforms"] == ["phone", "browser"]
    for bad in ({**GAME, "link": "javascript:alert(1)"}, {**GAME, "platforms": ["console"]}, {**GAME, "start_cost": "paid"}):
        assert c.post("/api/admin/games", json=bad).status_code == 422
    assert c.post("/api/admin/nft-collections", json={"name": "x", "me_symbol": "../stats"}).status_code == 422
    assert c.put("/api/admin/games/nope", json=GAME).status_code == 404
    qa_login(c, plan="lite")
    c.post(f"/api/nftgames/games/{g['id']}/steps/{g['steps'][0]['id']}", json={"done": True})
    # members get no button to a link X-Ray calls a likely scam; other links stay
    mine = {x["name"]: x for x in c.get("/api/nftgames/nfts").json()["items"]}
    assert mine["Free mint"]["link"] is None and mine["Free mint"]["link_blocked"] is True
    assert mine["On Tensor"]["link"] and mine["On Tensor"]["link_blocked"] is False
    game = c.get("/api/nftgames/games").json()["items"][0]
    assert (game["link"] is None) == (game["xray_site"]["label"] == "likely_scam") == game["link_blocked"]
    qa_login(c, role="admin")
    assert next(x for x in c.get("/api/admin/nft-collections").json()["items"] if x["name"] == "Free mint")["link"]
    assert c.delete(f"/api/admin/games/{g['id']}").json() == {"ok": True}
    assert c.get("/api/admin/games").json()["items"] == []
    assert c.delete(f"/api/admin/nft-collections/{fake['id']}").json() == {"ok": True}


def test_hidden_entries_and_starter_list(client, mdb):
    c = client
    qa_login(c, role="admin")
    c.post("/api/admin/games", json={**GAME, "status": "hidden"})
    assert c.post("/api/admin/nftgames/starter").json() == {"games": 0, "collections": len(nftgames.STARTER_COLLECTIONS)}   # games list is not empty
    assert c.post("/api/admin/nftgames/starter").json() == {"games": 0, "collections": 0}   # never doubled
    assert len(c.get("/api/admin/games").json()["items"]) == 1
    qa_login(c, plan="lite")
    assert c.get("/api/nftgames/games").json()["items"] == []                               # hidden from members
    assert len(c.get("/api/nftgames/nfts").json()["items"]) == len(nftgames.STARTER_COLLECTIONS)


def test_daily_recheck_updates_labels(seeded_client, mdb):
    assert JOBS["nftgames_recheck"][2] == "features.nftgames:job_recheck"
    from features import nftgames
    run(mdb.games.update_many({}, {"$set": {"xray": {"label": "likely_scam", "score": 90}}}))
    out = run(nftgames.job_recheck(Ctx(mdb, utcnow())))
    assert out["games"] == len(nftgames.STARTER_GAMES) and out["collections"] == len(nftgames.STARTER_COLLECTIONS)
    assert len(out["label_changes"]) == len(nftgames.STARTER_GAMES)
    assert run(mdb.games.find_one({"name": "Pixels"}))["xray"]["label"] != "likely_scam"


async def test_gaming_category_live_adapter():
    from market.live import LiveMarket
    client, seen = _mock({"/coins/markets": (200, [
        {"id": "immutable-x", "symbol": "imx", "name": "Immutable", "market_cap_rank": 62, "current_price": 0.52,
         "market_cap": 1.0e9, "total_volume": 4e7, "price_change_percentage_24h": -2.5}])})
    rows = await LiveMarket(client).category_coins("gaming", 10)
    assert rows[0]["symbol"] == "IMX" and rows[0]["price_usd"] == 0.52 and "category=gaming" in seen[0]


def _row(sym, cid, cap, vol=None):
    return {"id": cid, "symbol": sym, "price_usd": 1.0, "ath_usd": 50.0, "market_cap_usd": cap,
            "volume_24h_usd": cap * 0.1 if vol is None else vol}


# CoinGecko's gaming coins on 6 Dec 2026 (market value, 24h trading, USD), plus coins that must never show.
ROWS = [_row("GOMINING", "gmt-token", 137e6), _row("FLOKI", "floki", 136e6), _row("RLB", "rollbit-coin", 70e6),
        _row("ONE", "cross-2", 59e6), _row("APE", "apecoin", 36e6),
        _row("BEAM", "beam-2", 177e6, 8.2e6), _row("MANA", "decentraland", 94e6, 10.8e6), _row("AXS", "axie-infinity", 87e6, 23.5e6),
        _row("SAND", "the-sandbox", 82e6, 26.3e6), _row("IMX", "immutable-x", 69e6, 5.9e6), _row("SUPER", "superfarm", 60e6, 4.8e6),
        _row("GALA", "gala", 59e6, 22.2e6), _row("ENJ", "enjincoin", 30.5e6, 3.1e6), _row("WEMIX", "wemix-token", 50e6, 0.4e6),
        _row("RON", "ronin", 21.8e6, 0.45e6), _row("NOT", "notcoin", 21.6e6, 3.9e6), _row("CATI", "catizen", 20.8e6, 2.4e6),
        _row("NXPC", "nexpace", 20.7e6, 2.7e6), _row("YGG", "yield-guild-games", 15.9e6, 2.5e6), _row("ILV", "illuvium", 15.6e6, 1.45e6),
        _row("GMT", "stepn", 12.9e6, 4e6), _row("WAXP", "wax", 12.9e6, 0.93e6), _row("SLP", "smooth-love-potion", 12.6e6, 0.93e6),
        _row("BIGTIME", "big-time", 12e6, 12.9e6), _row("XAI", "xai-blockchain", 8.9e6, 4.2e6), _row("PORTAL", "portal-2", 8.2e6, 5.9e6),
        _row("ALICE", "my-neighbor-alice", 7.62e6, 15.7e6), _row("ACE", "endurance", 7.58e6, 1.6e6), _row("GODS", "gods-unchained", 7.5e6, 60_000),
        _row("WOD", "world-of-dypians", 7.3e6, 0.73e6), _row("NAKA", "nakamoto-games", 6e6, 0.62e6), _row("HMSTR", "hamster-kombat", 5.8e6, 1.9e6),
        _row("PRIME", "echelon-prime", 5.7e6, 0.17e6), _row("TLM", "alien-worlds", 5e6, 3.2e6), _row("GUN", "gunz", 4.5e6, 2.5e6),
        _row("MAVIA", "heroes-of-mavia", 4.2e6, 0.83e6), _row("PIXEL", "pixels", 1.8e6, 5e6), _row("TINY", "pixels", 0.5e6)]
BN = {"BEAMX", "MANA", "AXS", "SAND", "IMX", "SUPER", "GALA", "ENJ", "NOT", "CATI", "NXPC", "YGG", "ILV", "GMT", "WAXP", "SLP",
      "BIGTIME", "XAI", "PORTAL", "ALICE", "ACE", "HMSTR", "TLM", "GUN", "PIXEL", "FLOKI", "ONE", "APE", "TINY"}
KC = {"WEMIX", "MANA", "AXS", "SAND", "IMX", "SUPER", "GALA", "ENJ", "NOT", "CATI", "NXPC", "YGG", "ILV", "GMT", "SLP", "BIGTIME",
      "XAI", "PORTAL", "ALICE", "ACE", "GODS", "WOD", "NAKA", "HMSTR", "TLM", "GUN", "MAVIA", "PIXEL", "GOMINING"}


def _syms(risk, rows=ROWS, **kw):
    return [r["symbol"] for r in nftgames.pick_tokens(rows, BN, KC, risk, **kw)]


def test_game_tokens_are_eight_different_game_coins_for_each_risk_level():
    """6 Dec: "show 8 for all the risk appetites but they should be unique". Never a casino, meme, mining or
    same-ticker coin; never one off both exchanges (Ronin), too small (TINY) or barely traded (GODS, PRIME)."""
    safe, moderate, aggressive = _syms("safe"), _syms("moderate"), _syms("aggressive")
    assert all(len(x) == 8 for x in (safe, moderate, aggressive))
    assert len(set(safe) | set(moderate) | set(aggressive)) == 24                       # no coin in two lists
    junk = {"GOMINING", "FLOKI", "RLB", "ONE", "APE", "RON", "TINY", "GODS", "PRIME"}
    assert not junk & (set(safe) | set(moderate) | set(aggressive))
    assert safe == ["BEAM", "MANA", "AXS", "SAND", "IMX", "SUPER", "GALA", "ENJ"]       # the largest, well traded
    assert moderate == ["NOT", "CATI", "NXPC", "YGG", "ILV", "GMT", "BIGTIME", "XAI"]   # the next 8
    # the riskiest, well-traded first; MAVIA (under $1M a day, the smallest of the quiet ones) is left out
    assert aggressive == ["ALICE", "ACE", "HMSTR", "TLM", "GUN", "PIXEL", "WOD", "NAKA"]
    assert {r["risk"] for r in nftgames.pick_tokens(ROWS, BN, KC, "safe")} == {"low"}
    assert {r["risk"] for r in nftgames.pick_tokens(ROWS, BN, KC, "aggressive")} == {"high"}
    by = {r["symbol"]: r for r in nftgames.pick_tokens(ROWS, BN, KC, "safe")}
    assert by["BEAM"]["venues"] == ["Binance"] and by["MANA"]["venues"] == ["Binance", "KuCoin"]  # BEAMX on Binance
    assert by["MANA"]["from_high_pct"] == -98
    assert nftgames.pick_tokens([_row("AXS", "axie-infinity", 86e6) | {"price_usd": 0.4979, "ath_usd": 166}], BN, KC, "safe")[0]["from_high_pct"] == -99


def test_game_tokens_stay_unique_when_fewer_than_24_coins_qualify():
    pool = nftgames.token_pool(ROWS[:-14], BN, KC)                                       # 6 Dec rows down to PORTAL
    split = nftgames.split_tokens(pool)
    sizes = [len(split[k]) for k in ("safe", "moderate", "aggressive")]
    assert sizes[0] == 8 and sum(sizes) == len(pool) and abs(sizes[1] - sizes[2]) <= 1
    assert len({r["symbol"] for k in split for r in split[k]}) == len(pool)


def test_game_tokens_when_exchange_lists_cannot_be_read_and_team_coins():
    assert len(_syms("safe")) == 8
    assert "RON" in [r["symbol"] for r in nftgames.token_pool(ROWS, None, None)]       # check skipped
    rows = ROWS + [_row("NEWG", "some-new-game", 9e6)]
    assert "NEWG" in [r["symbol"] for r in nftgames.token_pool(rows, BN | {"NEWG"}, KC, frozenset({"NEWG"}))]
    assert "NEWG" not in [r["symbol"] for r in nftgames.token_pool(rows, BN | {"NEWG"}, KC)]


@pytest.mark.parametrize("risk", ["safe", "moderate", "aggressive"])
def test_games_tab_follows_the_members_plan(seeded_client, risk):
    c = seeded_client
    qa_login(c, plan="lite")
    c.post("/api/plan", json={"goal_name": "Bike", "target_inr": 200000, "lump_sum_inr": 20000, "monthly_inr": 5000,
                              "years": 3, "risk": risk})
    t = c.get("/api/nftgames/games").json()["game_tokens"]
    assert t["plan_risk"]["risk"] == risk and t["risk"] == risk and len(t["items"]) == 8
    assert t["items"] == t["sets"][risk]["items"] and t["picked"] == t["sets"][risk]["picked"]
    every = [x["symbol"] for lvl in ("safe", "moderate", "aggressive") for x in t["sets"][lvl]["items"]]
    assert len(every) == 24 and len(set(every)) == 24                                  # all three lists, all different
    levels = [x["risk"] for x in t["items"]]
    if risk == "safe":
        assert set(levels) == {"low"}
    if risk == "aggressive":
        assert set(levels) == {"high"}
    from market.fake import GAMING
    assert set(every) <= set(GAMING) - {"RON"}
def test_each_collection_gets_its_own_risk_from_how_it_trades():
    """6 Dec: every collection showed "Link X-Ray: Looks safe · 7" (the link check, the same for every Magic Eden
    link). Real numbers from Magic Eden that day, SOL at about ₹5,500."""
    def f(floor, listed, vol):
        return {"amount": floor, "unit": "SOL", "source": "magiceden", "listed": listed, "volume_7d": vol}
    lads = nftgames.rate_collection(f(9.05, 159, 510.4), 5500)
    assert lads["risk"] == "low" and lads["sold_week"] == 56 and lads["weeks_of_listings"] == 2.8
    assert lads["volume_7d_inr"] == pytest.approx(510.4 * 5500, rel=0.01)
    assert nftgames.rate_collection(f(3.35, 520, 216), 5500)["risk"] == "medium"      # Okay Bears: 8 weeks of listings
    assert nftgames.rate_collection(f(0.79, 422, 67), 5500)["risk"] == "medium"       # y00ts: ₹3.7 lakh a week
    assert nftgames.rate_collection(f(0.36, 969, 7), 5500)["risk"] == "high"          # thin: ₹38,500 a week
    assert nftgames.rate_collection(f(25, 12, 62), 5500)["risk"] == "high"            # only ~2 sold
    assert nftgames.rate_collection(f(9.05, 159, 510.4), None)["risk"] == "low"       # no rupee rate: SOL rule
    assert nftgames.rate_collection({"amount": 0.05, "unit": "ETH", "source": "team"}, 5500) is None
    assert nftgames.rate_collection(None, 5500) is None


def test_nfts_tab_rates_each_collection(seeded_client):
    c = seeded_client
    qa_login(c, plan="lite")
    items = c.get("/api/nftgames/nfts").json()["items"]
    me = [x for x in items if x["me_symbol"]]
    assert me and all(x["rating"] and x["rating"]["risk"] in ("low", "medium", "high") for x in me)
    assert all(x["rating"] is None for x in items if not x["me_symbol"])          # OpenSea: not rated
