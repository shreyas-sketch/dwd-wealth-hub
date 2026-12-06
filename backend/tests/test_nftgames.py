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
    coins = d["gaming_coins"]
    assert coins[0]["symbol"] == "IMX" and len(coins) == 8
    assert [x["market_cap_usd"] for x in coins] == sorted((x["market_cap_usd"] for x in coins), reverse=True)
    assert all(x["inr"] and x["usd"] for x in coins)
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


def test_gaming_coins_leave_out_casino_meme_and_mining_coins():
    """6 Dec: CoinGecko's "gaming" group had RLB (casino), FLOKI (meme), GOMINING and GEOD in its top 10."""
    rows = [{"symbol": s, "price_usd": 1.0, "market_cap_usd": cap} for s, cap in
            [("GOMINING", 900), ("FLOKI", 800), ("GEOD", 700), ("MANA", 600), ("RLB", 500), ("AXS", 400),
             ("ONE", 300), ("SPS", 200), ("NEWGAME", 100), ("SAND", 50), ("PIXEL", 0)]]
    assert [r["symbol"] for r in nftgames.game_coins(rows, set())] == ["MANA", "AXS", "SAND", "PIXEL"]
    # a coin of a game the team lists is shown too
    assert [r["symbol"] for r in nftgames.game_coins(rows, {"newgame", None})] == ["MANA", "AXS", "NEWGAME", "SAND", "PIXEL"]
    assert len(nftgames.game_coins([{**rows[3], "symbol": "AXS"}] * 15, set())) == 10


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
