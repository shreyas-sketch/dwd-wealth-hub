"""Login from any country, and Admin › Users › Change number."""
import pytest
from conftest import login, qa_login, run

from accounts.phone import InvalidPhone, mask, normalise_mobile


@pytest.mark.parametrize("raw,country,want", [
    ("98765 43210", "IN", "+919876543210"), ("09876543210", "IN", "+919876543210"),
    ("919876543210", "IN", "+919876543210"), ("+91 98765-43210", "GB", "+919876543210"),
    ("07400 123456", "GB", "+447400123456"), ("7400123456", "gb", "+447400123456"),
    ("+44 7400 123456", "IN", "+447400123456"), ("0044 7400 123456", "IN", "+447400123456"),
    ("(650) 253-0000", "US", "+16502530000"), ("50 123 4567", "AE", "+971501234567"),
])
def test_numbers_become_e164(raw, country, want):
    assert normalise_mobile(raw, country) == want


@pytest.mark.parametrize("raw,country", [
    ("12345", "IN"), ("9999999999", "IN"), ("", "GB"), ("447400123456", "IN"), ("123", "US"),
    ("020 7946 0018", "GB"),           # London landline
    ("7400123456", "ZZ"), ("+999123456789", "IN"),
])
def test_bad_numbers_are_refused(raw, country):
    with pytest.raises(InvalidPhone):
        normalise_mobile(raw, country)


def test_mask_shows_the_country():
    assert mask("+919876543210") == "+91 98•••••210"
    assert mask("+447400123456") == "+44 74•••••456"


def _otp(client, **who):
    d = client.post("/api/auth/otp/request", json=who)
    assert d.status_code == 200, d.text
    d = d.json()
    r = client.post("/api/auth/otp/verify", json={**who, "challenge_id": d["challenge_id"], "code": d["dev_code"]})
    assert r.status_code == 200, r.text
    return d, r.json()


def test_uk_member_signs_up_and_no_indian_number_is_used(client, mdb):
    d, out = _otp(client, phone="07400 123456", country="GB")
    assert d["sent_to"].startswith("+44 ") and out["is_new"] and out["user"]["phone"] == "+447400123456"
    assert run(mdb.otp_challenges.count_documents({"phone": {"$regex": r"^\+91"}})) == 0


def _member_and_admin(client):
    uid = login(client)["user"]["id"]
    client.post("/api/auth/logout")
    qa_login(client, role="admin")
    return uid


def test_admin_changes_number_and_account_follows(client, mdb):
    uid = _member_and_admin(client)
    r = client.post(f"/api/admin/users/{uid}/phone", json={"phone": "7400123456", "country": "GB"})
    assert r.status_code == 200 and r.json()["user"]["phone"] == "+447400123456"
    log = run(mdb.admin_actions.find_one({"action": "phone_changed"}))
    assert (log["old"], log["new"], log["user_id"]) == ("+919876543210", "+447400123456", uid)
    client.post("/api/auth/logout")
    _, out = _otp(client, phone="7400123456", country="GB")
    assert out["is_new"] is False and out["user"]["id"] == uid


def test_taken_number_needs_swap(client, mdb):
    second = _otp(client, phone="7400123456", country="GB")[1]["user"]["id"]
    client.post("/api/auth/logout")
    uid = _member_and_admin(client)
    body = {"phone": "7400123456", "country": "GB"}
    r = client.post(f"/api/admin/users/{uid}/phone", json=body)
    assert r.status_code == 409 and r.json()["detail"]["other"]["id"] == second
    assert run(mdb.users.count_documents({"phone": "+919876543210"})) == 1          # nothing moved yet
    assert client.post(f"/api/admin/users/{uid}/phone", json={**body, "swap": True}).status_code == 200
    phones = {str(u["_id"]): u["phone"] for u in run(mdb.users.find({}).to_list(10))}
    assert phones[uid] == "+447400123456" and phones[second] == "+919876543210"


def test_change_number_refusals(client):
    uid = _member_and_admin(client)
    url = f"/api/admin/users/{uid}/phone"
    code = lambda **b: client.post(url, json=b).json()["detail"]["code"]          # noqa: E731
    assert code(phone="123", country="GB") == "invalid_phone"
    assert code(phone="9876543210") == "same_phone"
    assert code(phone="9000000002", swap=True) == "admin_phone"
    me = client.get("/api/auth/me").json()["user"]["id"]
    assert client.post(f"/api/admin/users/{me}/phone", json={"phone": "9876500009"}).json()["detail"]["code"] == "admin_phone"


def test_members_cannot_change_numbers(client):
    uid = login(client)["user"]["id"]
    assert client.post(f"/api/admin/users/{uid}/phone", json={"phone": "9876500009"}).status_code == 403
