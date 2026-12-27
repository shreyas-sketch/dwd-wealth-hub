"""27 Dec: the AI key was rejected for 17 days; News Decoder emptied and nobody was told."""
from datetime import timedelta

import pytest

import llm
from growth.clock import utcnow
from jobs.registry import Ctx
from conftest import qa_login


class AuthenticationError(Exception):
    status_code = 401


class _Reply:
    stop_reason = "end_turn"

    def __init__(self, text):
        self.content = [type("B", (), {"type": "text", "text": text})()]


def _ai(monkeypatch, answer):
    """A live AI whose every call runs answer() (returns text or raises). Returns the list of calls."""
    calls = []

    class C:
        class messages:
            @staticmethod
            async def create(**kw):
                calls.append(kw)
                return _Reply(answer())
    monkeypatch.setattr(llm, "mode", lambda: "live")
    monkeypatch.setattr(llm, "_client", lambda: C())
    return calls


def _refuse():
    raise AuthenticationError("Error code: 401 - invalid x-api-key")


def _good():
    return '{"summary": "Plain words.", "what_it_means": "Not much.", "sentiment": "positive"}'


@pytest.fixture
def bound(mdb):
    import state
    old = state._db["db"]
    state.set_db(mdb)
    yield mdb
    state.set_db(old)


async def test_news_keeps_headlines_when_ai_is_refused_then_explains_them(bound, monkeypatch):
    from features import news
    calls = _ai(monkeypatch, _refuse)
    now = utcnow()
    out = await news.job_fetch(Ctx(bound, now))
    assert out == {"added": 6, "explained_later": 0, "waiting_for_ai": 6}
    assert len(calls) == 1                                    # a refused account isn't asked 40 times
    row = await bound.news.find_one({})
    assert row["title"] and row["url"] and row["summary"] is None and row["sentiment"] is None

    _ai(monkeypatch, _good)                                   # key fixed: the same stories get their summaries
    out = await news.job_fetch(Ctx(bound, now + timedelta(hours=2)))
    assert out["explained_later"] == 6 and out["waiting_for_ai"] == 0
    row = await bound.news.find_one({})
    assert row["summary"] == "Plain words." and row["sentiment"] == "positive" and "raw" not in row


async def test_one_bad_reply_does_not_stop_the_other_stories(bound, monkeypatch):
    from features import news
    n = {"i": 0}

    def second_fails():
        n["i"] += 1
        return "not json" if n["i"] == 2 else _good()
    _ai(monkeypatch, second_fails)
    out = await news.job_fetch(Ctx(bound, utcnow()))
    assert out["added"] == 6 and out["waiting_for_ai"] == 1 and n["i"] == 6


def test_news_api_shows_a_story_without_a_summary(seeded_client, mdb):
    import asyncio
    qa_login(seeded_client)
    asyncio.run(mdb.news.insert_one({"_id": "x", "title": "Headline", "source": "Decrypt", "url": "https://e.com/x",
                                     "published_at": utcnow(), "coins": [], "summary": None, "what_it_means": None,
                                     "sentiment": None, "raw": "private"}))
    item = next(i for i in seeded_client.get("/api/news").json()["items"] if i["id"] == "x")
    assert item["title"] == "Headline" and item["summary"] is None and item["sentiment"] is None and "raw" not in item


async def test_status_keeps_the_first_time_and_clears_when_ai_works(bound, monkeypatch):
    ask = dict(task="xray", system="s", prompt="p", fake=lambda: {})
    _ai(monkeypatch, _refuse)
    with pytest.raises(llm.LLMError):
        await llm.complete_json(**ask)
    first = await bound.ai_status.find_one({"_id": "account"})
    assert first["problem"] == "key_rejected" and first["since"]
    llm.reset_account()                                       # another worker, or a restart
    with pytest.raises(llm.LLMError):
        await llm.complete_json(**ask)
    again = await bound.ai_status.find_one({"_id": "account"})
    assert again["since"] == first["since"]
    assert "x-api-key" not in str(again)
    _ai(monkeypatch, _good)
    await llm.complete_json(**ask)
    assert (await bound.ai_status.find_one({"_id": "account"}))["problem"] is None


def test_which_errors_mean_the_whole_account_is_refused():
    assert llm.account_problem(AuthenticationError("x")) == "key_rejected"
    assert llm.account_problem(Exception("Your credit balance is too low to access the API")) == "no_credit"
    assert llm.account_problem(Exception("Error code: 529 - overloaded")) is None


def test_ai_status_is_admin_only(seeded_client, mdb):
    import asyncio
    asyncio.run(mdb.ai_status.replace_one({"_id": "account"}, {"_id": "account", "problem": "key_rejected",
                                                              "since": utcnow(), "checked_at": utcnow()}, upsert=True))
    qa_login(seeded_client)
    assert seeded_client.get("/api/admin/ai-status").status_code == 403
    qa_login(seeded_client, role="admin")
    r = seeded_client.get("/api/admin/ai-status").json()
    assert r["problem"] == "key_rejected" and r["since"]


def test_trending_coins_cannot_push_new_listings_off_the_radar(seeded_client, mdb):
    import asyncio
    now = utcnow()

    async def fill():
        await mdb.radar_items.delete_many({})
        await mdb.radar_items.insert_many([{"_id": f"trending:cg:T{i}", "symbol": f"T{i}", "kind": "trending",
                                            "seen_at": now} for i in range(80)])
        await mdb.radar_items.insert_one({"_id": "new_listing:binance:NEW", "symbol": "NEW", "kind": "new_listing",
                                          "venue": "binance", "seen_at": now - timedelta(days=5),
                                          "listed_at": now - timedelta(days=5)})
    asyncio.run(fill())
    qa_login(seeded_client)
    items = seeded_client.get("/api/radar").json()["items"]
    assert items[0]["symbol"] == "NEW" and sum(i["kind"] == "trending" for i in items) == 40
