"""News Decoder feed: every site gets a turn, old stories aren't re-read, and stories that aren't about crypto are hidden."""
from datetime import timedelta

import pytest
from conftest import run

from features import news
from growth.clock import utcnow


class Ctx:
    def __init__(self, db, now):
        self.db, self.now = db, now


@pytest.fixture
def bound(mdb, monkeypatch):
    import state
    state.set_db(mdb)
    monkeypatch.setenv("NEWS_MODE", "live")
    return mdb


def _story(source, n, now, hours):
    return {"title": f"{source} {n}", "source": source, "url": f"https://x.test/{source}/{n}",
            "published_at": now - timedelta(hours=hours), "coins": [], "raw": f"{source} {n}"}


def _feed(monkeypatch, items):
    async def fetch():
        return items
    monkeypatch.setattr(news, "_fetch_rss", fetch)


def test_newest_stories_of_every_site_get_in(bound, monkeypatch):
    now = utcnow()
    _feed(monkeypatch, [_story(s, n, now, n) for s, count in (("CoinDesk", 15), ("Cointelegraph", 30), ("Decrypt", 36))
                        for n in range(count)])
    assert run(news.job_fetch(Ctx(bound, now)))["added"] == news.NEW_PER_RUN
    assert run(bound.news.count_documents({"source": "Decrypt"})) >= 10
    # The next run carries on with the stories that didn't fit.
    assert run(news.job_fetch(Ctx(bound, now)))["added"] == news.NEW_PER_RUN


def test_stories_past_the_keep_limit_are_not_read_again(bound, monkeypatch):
    now = utcnow()
    _feed(monkeypatch, [_story("Decrypt", 1, now, 24 * (news.KEEP_DAYS + 1)), _story("Decrypt", 2, now, 1)])
    assert run(news.job_fetch(Ctx(bound, now)))["added"] == 1


def test_a_date_without_a_time_zone_is_read_as_utc():
    xml = b"<rss><item><title>A</title><link>https://x.test/a</link><pubDate>Sun, 27 Dec 2026 18:00:00 -0000</pubDate></item></rss>"
    assert news.parse_rss("Decrypt", xml)[0]["published_at"].tzinfo is not None


def test_story_that_is_not_about_crypto_is_hidden(bound, client, monkeypatch):
    client.post("/api/qa/login", json={})
    now = utcnow()

    async def add():
        for i, about in enumerate((True, False, None)):
            await bound.news.insert_one({"_id": f"n{i}", "title": f"T{i}", "source": "Decrypt", "url": "https://x.test",
                                         "published_at": now, "coins": ["BTC"], "summary": "s",
                                         **({} if about is None else {"about_crypto": about})})
    run(add())
    out = client.get("/api/news").json()
    assert {"n0", "n2"} <= {i["id"] for i in out["items"]} and "n1" not in {i["id"] for i in out["items"]}
    assert isinstance(out["your_coins"], list)
