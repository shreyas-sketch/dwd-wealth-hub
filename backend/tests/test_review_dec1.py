"""Review 1 Dec 2026: logged-out X-Ray limit, X-Ray false 'likely scam' labels, one basket buy at a time."""
import pytest

from conftest import qa_login, run


# ---------------------------------------------------------------- logged-out X-Ray limit ----
def _fresh_cookie(client) -> str:
    client.cookies.clear()
    r = client.post("/api/events", json={"name": "page_view", "props": {"path": "/"}})
    return r.cookies.get("cz_anon")


def test_fresh_cookie_from_events_gets_no_fresh_allowance(client, monkeypatch):
    """A script took a new signed cookie from POST /api/events before every check: each got a full allowance."""
    monkeypatch.setenv("ANON_XRAY_VISITORS_PER_IP_DAY", "3")
    codes = []
    for i in range(6):
        cookie = _fresh_cookie(client)
        client.cookies.clear()
        client.cookies.set("cz_anon", cookie)
        r = client.post("/api/xray", json={"query": f"is message {i} from support a scam or not"})
        codes.append(r.status_code)
    assert codes == [200, 200, 200, 402, 402, 402]
    assert r.json()["detail"]["signup"] is True                 # the page offers the free account


def test_returning_visitor_uses_own_allowance_not_the_networks(client, mdb, monkeypatch):
    monkeypatch.setenv("ANON_XRAY_VISITORS_PER_IP_DAY", "2")
    run(mdb.settings.replace_one({"_id": "app"}, {"_id": "app", "anon_xray_per_day": 3}, upsert=True))
    client.cookies.set("cz_anon", _fresh_cookie(client))
    assert [client.post("/api/xray", json={"query": q}).status_code for q in ("BTC", "ETH", "SOL", "XRP")] \
        == [200, 200, 200, 402]                                  # 3 for this visitor, 1 visitor slot used
    client.cookies.set("cz_anon", _fresh_cookie(client))
    assert client.post("/api/xray", json={"query": "BTC"}).status_code == 200       # 2nd visitor on the network
    client.cookies.set("cz_anon", _fresh_cookie(client))
    assert client.post("/api/xray", json={"query": "BTC"}).status_code == 402       # 3rd: network allowance used


def test_old_nocookie_variable_still_sets_the_cap(monkeypatch):
    from features.xray import anon_visitors_per_ip_day
    monkeypatch.delenv("ANON_XRAY_VISITORS_PER_IP_DAY", raising=False)
    monkeypatch.setenv("ANON_XRAY_NOCOOKIE_PER_IP_DAY", "7")
    assert anon_visitors_per_ip_day() == 7
    monkeypatch.setenv("ANON_XRAY_VISITORS_PER_IP_DAY", "9")
    assert anon_visitors_per_ip_day() == 9


def test_logged_in_members_are_not_counted_against_the_network(client, monkeypatch):
    monkeypatch.setenv("ANON_XRAY_VISITORS_PER_IP_DAY", "1")
    qa_login(client)
    assert all(client.post("/api/xray", json={"query": "BTC"}).status_code == 200 for _ in range(3))


# ---------------------------------------------------------------- X-Ray false 'likely scam' labels ----
@pytest.mark.parametrize("url", ["bookxpress.in", "https://www.lookxyz.com", "tokocrypto.com", "https://thebinary.app"])
def test_brand_letters_inside_another_word_are_not_a_copy(url):
    from features.xray import link_flags, score_of
    red, green = link_flags(url)
    assert not any(f.get("decisive") for f in red), red
    assert score_of(red, green)[1] != "likely_scam"


@pytest.mark.parametrize("url,brand", [("binance-bonus.com", "binance"), ("okx-airdrop.xyz", "okx"),
                                       ("okxrewards.io", "okx"), ("getbinancebonus.com", "binance"),
                                       ("secure.metamaskwallet.io", "metamask"), ("kucoin.support", "kucoin"),
                                       ("claim-trustwallet.net", "trustwallet")])
def test_sites_using_a_brand_name_are_still_likely_scams(url, brand):
    from features.xray import copied_brand, link_flags, score_of
    assert copied_brand(url) == brand
    red, green = link_flags(url)
    assert score_of(red, green)[1] == "likely_scam", red


def test_official_domains_are_not_copies():
    from features.xray import link_flags
    for url in ("binance.com", "www.kucoin.com", "academy.binance.com", "metamask.io"):
        assert not link_flags(url)[0], url


def test_everyday_words_in_messages_are_not_scam_lines():
    from features.xray import message_flags, score_of
    red, green = message_flags("Reminder: finish the multitasking module and the pumpkin recipe before our weekly call")
    assert red == [] and score_of(red, green)[1] == "safe"
    red, _ = message_flags("Can you finish the task I gave you before the review meeting tomorrow?")
    assert not any("task" in f["title"] for f in red)


@pytest.mark.parametrize("text,title", [
    ("Part time job! Complete simple tasks on your phone and earn 3000 daily", "Looks like a 'task' job scam"),
    ("Each task pays commission, join today", "Looks like a 'task' job scam"),
    ("Work from home, like and earn", "Looks like a 'task' job scam"),
    ("This coin will pump hard, 100x gem alert", "Hype words"),
])
def test_real_scam_lines_are_still_caught(text, title):
    from features.xray import message_flags
    assert title in {f["title"] for f in message_flags(text)[0]}


# ---------------------------------------------------------------- one basket buy at a time ----
def test_basket_buy_refused_while_the_last_one_is_running(seeded_client, mdb):
    from jobs.registry import claim_lock
    c = seeded_client
    me = qa_login(c)["user"]
    core = next(b for b in c.get("/api/baskets").json()["items"] if b["name"].startswith("Bitcoin"))
    c.post("/api/autopilot/link", json={"venue": "kucoin", "api_key": "goodkey1234", "api_secret": "secret12345",
                                        "passphrase": "pp"})
    assert run(claim_lock(mdb, f"basket_invest:{me['id']}", minutes=2, owner="other-request"))
    r = c.post(f"/api/baskets/{core['id']}/invest", json={"venue": "kucoin", "amount_inr": 10000})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "in_progress"
    assert run(mdb.dca_buys.count_documents({})) == 0                       # nothing was bought
    run(mdb.job_locks.delete_many({}))
    ok = c.post(f"/api/baskets/{core['id']}/invest", json={"venue": "kucoin", "amount_inr": 10000})
    assert ok.status_code == 200
    again = c.post(f"/api/baskets/{core['id']}/invest", json={"venue": "kucoin", "amount_inr": 10000})
    assert again.status_code == 200                                         # lock released after each buy
