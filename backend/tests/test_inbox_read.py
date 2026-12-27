"""Opening an alert marks that one read, and only for its owner."""
from conftest import run

from growth.clock import utcnow


def test_read_one_alert(client):
    import state
    client.post("/api/qa/login", json={})
    uid = client.get("/api/auth/me").json()["user"]["id"]
    row = {"kind": "event", "title": "t", "body": "b", "at": utcnow(), "read": False}

    async def add():
        await state.db().inbox.insert_many([{"_id": f"{uid}:ev:1", "user_id": uid, **row}, {"_id": f"{uid}:ev:2", "user_id": uid, **row},
                                            {"_id": "other:ev:1", "user_id": "other", **row}])
    run(add())
    assert client.post("/api/inbox/read", json={"id": f"{uid}:ev:1"}).json() == {"unread": 1}
    assert client.post("/api/inbox/read", json={"id": "other:ev:1"}).json() == {"unread": 1}

    async def other():
        return await state.db().inbox.find_one({"_id": "other:ev:1"})
    assert run(other())["read"] is False
