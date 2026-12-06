"""Admin › Feature usage (6 Dec): out of all members, how many opened and used each feature."""
from conftest import qa_login

PLAN = {"goal_name": "Bike", "target_inr": 200000, "lump_sum_inr": 20000, "monthly_inr": 5000, "years": 3, "risk": "moderate"}


def _member(c, n):
    c.cookies.clear()
    return qa_login(c, phone=f"+91955500{n:04d}")


def test_usage_counts_each_member_once_per_feature_out_of_all_members(client):
    c = client
    _member(c, 1)                                           # opens X-Ray, runs 2 checks, saves a plan, trades paper
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app/xray"}})
    c.post("/api/xray", json={"query": "BTC"})
    c.post("/api/xray", json={"query": "ETH"})
    pid = c.post("/api/plan", json=PLAN).json()["id"]
    assert c.post("/api/paper/start", json={"plan_id": pid}).status_code == 200
    c.post("/api/paper/trade", json={"symbol": "BTC", "side": "buy", "amount_inr": 1000})
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app/coin/BTC"}})
    _member(c, 2)                                           # only looks at X-Ray and the plan screen
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app/xray"}})
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app/plan"}})
    _member(c, 3)                                           # logs in and sees only Today, which loads verdicts
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app"}})
    c.get("/api/verdicts/today")                            # records verdicts_viewed: must not count as opening Verdicts
    c.cookies.clear()
    qa_login(c, role="admin")                               # staff: never counted
    c.post("/api/xray", json={"query": "SOL"})
    c.post("/api/events", json={"name": "page_view", "props": {"path": "/app/xray"}})

    d = c.get("/api/admin/usage").json()
    f = {r["key"]: r for r in d["features"]}
    assert d["total_users"] >= 3
    total = d["total_users"]
    assert (f["xray"]["opened"], f["xray"]["used"], f["xray"]["uses"]) == (2, 1, 2)
    assert f["xray"]["used_pct"] == round(100 / total, 1)
    assert (f["plan"]["opened"], f["plan"]["used"]) == (2, 1)
    assert (f["paper"]["used"], f["paper"]["opened"]) == (1, 1)       # started + traded: one person, not two
    assert f["paper"]["uses"] >= 2
    assert f["verdicts"]["opened"] == 1 and f["verdicts"]["used"] is None   # a screen with no action: opened only
    assert f["today"]["opened"] == 1                        # member 3 saw Today; Today's data load isn't a Verdicts visit
    assert d["active_users"] + d["inactive_users"] == total

    people = c.get("/api/admin/usage/xray").json()
    assert people["total"] == 2 and people["items"][0]["uses"] == 2 and people["items"][0]["phone"].endswith("0001")
    assert people["items"][1]["uses"] == 0                  # opened only
    assert c.get("/api/admin/usage/nope").status_code == 404

    from growth.clock import IST, utcnow
    today = utcnow().astimezone(IST).date().isoformat()
    assert c.get("/api/admin/usage", params={"start": today, "end": today}).json()["features"][1]["used"] == 1
    assert c.get("/api/admin/usage", params={"start": "2020-01-01", "end": "2020-01-02"}).json()["total_users"] == 0
    c.cookies.clear()
    _member(c, 4)
    assert c.get("/api/admin/usage").status_code in (401, 403)


def test_screen_paths_map_to_features():
    from admin.routes import _screen_of
    assert _screen_of("/app") == "today" and _screen_of("/app/") == "today"
    assert _screen_of("/app/coin/ETH") == "verdicts" and _screen_of("/app/verdicts") == "verdicts"
    assert _screen_of("/app/nft-games?tab=nfts") == "nftgames" and _screen_of("/app/xray") == "xray"
    assert _screen_of("/app/inbox") is None and _screen_of("/") is None and _screen_of(None) is None
