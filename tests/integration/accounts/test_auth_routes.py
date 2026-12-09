"""The auth HTTP routes end to end: register, login, cookie, refresh rotation, sessions
("my devices"), password change and `PATCH /me`."""

from datetime import UTC, datetime, timedelta

import pytest
from bson import ObjectId

from agentflow.db.repositories.sessions import hash_token
from tests.integration.accounts.conftest import GOOD, bearer, login, signup

CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


async def sign_in(http, email="a@test.com", agent=None):
    """Register (if needed) and sign in; returns (access_token, refresh_cookie)."""
    await http.post("/api/auth/register", json={"name": "A", "email": email, "password": GOOD})
    response = await login(http, email, headers={"User-Agent": agent} if agent else None)
    assert response.status_code == 200, response.text
    return response.json()["access_token"], http.cookies["refresh_token"]


# --- the original contract, unchanged --------------------------------------------------


async def test_register_login_me_flow(http):
    created = await http.post(
        "/api/auth/register", json={"name": "A", "email": "a@test.com", "password": GOOD}
    )
    assert created.status_code == 201
    assert set(created.json()) == {"user_id", "name", "email", "role", "is_active", "created_at"}

    logged_in = await login(http)
    assert logged_in.status_code == 200
    assert "refresh_token" in logged_in.cookies
    body = logged_in.json()
    assert body["token_type"] == "bearer"
    assert set(body) == {"access_token", "token_type", "user"}
    assert set(body["user"]) == {"user_id", "name", "email", "role", "is_active", "created_at"}

    me = await http.get("/api/auth/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "a@test.com"
    assert "password_hash" not in me.text


async def test_access_token_is_not_put_in_a_cookie(http):
    await signup(http)
    assert "access_token" not in (await login(http)).cookies


async def test_refresh_cookie_is_http_only_scoped_and_lax(http):
    await signup(http)
    header = (await login(http)).headers["set-cookie"].lower()
    assert header.startswith("refresh_token=")
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/api/auth" in header


async def test_refresh_cookie_lifetime_is_about_the_session_lifetime(http):
    await signup(http)
    header = (await login(http)).headers["set-cookie"].lower()
    max_age = int(header.split("max-age=")[1].split(";")[0])
    assert 7 * 86400 - 60 <= max_age <= 7 * 86400


async def test_me_requires_auth(http):
    assert (await http.get("/api/auth/me")).status_code == 401


async def test_me_rejects_a_garbage_token(http):
    assert (await http.get("/api/auth/me", headers=bearer("not.a.jwt"))).status_code == 401


async def test_me_rejects_a_suspended_user(http, adb, user_token):
    await adb.users.update_one({"email": "a@test.com"}, {"$set": {"status": "suspended"}})
    assert (await http.get("/api/auth/me", headers=bearer(user_token))).status_code == 401


async def test_duplicate_register_returns_409(http):
    await signup(http)
    again = await http.post(
        "/api/auth/register", json={"name": "A", "email": "A@test.com", "password": GOOD}
    )
    assert again.status_code == 409


async def test_weak_password_returns_400(http):
    response = await http.post(
        "/api/auth/register", json={"name": "A", "email": "a@test.com", "password": "short"}
    )
    assert response.status_code == 400


async def test_bad_credentials_return_401(http):
    await signup(http)
    assert (await login(http, password="wrong-password")).status_code == 401


async def test_lockout_returns_429(http):
    await signup(http)
    for _ in range(5):
        await login(http, password="wrong")
    assert (await login(http)).status_code == 429


async def test_malformed_body_returns_422(http):
    assert (await http.post("/api/auth/login", json={"email": "a@test.com"})).status_code == 422


# --- refresh --------------------------------------------------------------------------------


async def test_refresh_uses_the_cookie_and_rotates_it(http):
    _, first = await sign_in(http)
    response = await http.post("/api/auth/refresh")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "user"}
    assert http.cookies["refresh_token"] != first
    me = await http.get("/api/auth/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200


async def test_the_refreshed_access_token_belongs_to_the_same_session(http):
    token, _ = await sign_in(http)
    before = (await http.get("/api/auth/sessions", headers=bearer(token))).json()["items"]
    refreshed = (await http.post("/api/auth/refresh")).json()["access_token"]
    after = (await http.get("/api/auth/sessions", headers=bearer(refreshed))).json()["items"]
    assert [s["session_id"] for s in after] == [s["session_id"] for s in before]
    assert after[0]["current"] is True


async def test_refresh_without_a_cookie_is_401(http):
    assert (await http.post("/api/auth/refresh")).status_code == 401


async def test_refresh_with_a_garbage_cookie_is_401(http):
    response = await http.post("/api/auth/refresh", headers={"Cookie": "refresh_token=garbage"})
    assert response.status_code == 401


async def test_replayed_refresh_token_is_401_and_audited_once(http, adb):
    _, stolen = await sign_in(http)
    await http.post("/api/auth/refresh")  # rotates; `stolen` is now spent

    http.cookies.clear()
    replay = await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={stolen}"})
    assert replay.status_code == 401
    assert await adb.audit_log.count_documents({"event": "token_reuse_detected"}) == 1


async def test_replay_also_kills_the_legitimate_successor(http):
    _, stolen = await sign_in(http)
    await http.post("/api/auth/refresh")
    successor = http.cookies["refresh_token"]

    http.cookies.clear()
    await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={stolen}"})

    http.cookies.clear()
    after = await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={successor}"})
    assert after.status_code == 401


async def test_replay_also_ends_the_access_token_of_that_session(http):
    token, stolen = await sign_in(http)
    await http.post("/api/auth/refresh")
    http.cookies.clear()
    await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={stolen}"})
    assert (await http.get("/api/auth/me", headers=bearer(token))).status_code == 401


async def test_refresh_of_a_suspended_account_is_401_and_ends_the_session(http, adb):
    await sign_in(http)
    await adb.users.update_one({"email": "a@test.com"}, {"$set": {"status": "suspended"}})
    assert (await http.post("/api/auth/refresh")).status_code == 401
    session = await adb.sessions.find_one({})
    assert session["revoked_at"] is not None


async def test_refresh_after_the_session_expired_is_401(http, adb):
    await sign_in(http)
    await adb.sessions.update_one({}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(minutes=1)}})
    assert (await http.post("/api/auth/refresh")).status_code == 401


async def test_the_cookie_after_a_refresh_does_not_extend_the_session(http, adb):
    await sign_in(http)
    original = (await adb.sessions.find_one({}))["expires_at"]
    await http.post("/api/auth/refresh")
    await http.post("/api/auth/refresh")
    assert (await adb.sessions.find_one({}))["expires_at"] == original


# --- logout ---------------------------------------------------------------------------------


async def test_logout_clears_the_cookie_and_blocks_refresh(http):
    await sign_in(http)
    out = await http.post("/api/auth/logout")
    assert out.status_code == 200 and out.json() == {"status": "ok"}
    assert (await http.post("/api/auth/refresh")).status_code == 401


async def test_logout_ends_the_access_token_at_once(http):
    token, _ = await sign_in(http)
    await http.post("/api/auth/logout")
    assert (await http.get("/api/auth/me", headers=bearer(token))).status_code == 401


async def test_logout_without_a_cookie_still_succeeds(http):
    assert (await http.post("/api/auth/logout")).status_code == 200


async def test_logout_is_audited(http, adb):
    await sign_in(http)
    await http.post("/api/auth/logout")
    entry = await adb.audit_log.find_one({"event": "logout"})
    assert entry and entry["user_id"] and entry["session_id"]


# --- password change --------------------------------------------------------------------------


async def test_password_change_then_login_with_the_new_one(http):
    token, _ = await sign_in(http)
    changed = await http.post(
        "/api/auth/password",
        json={"current_password": GOOD, "new_password": "a-brand-new-password"},
        headers=bearer(token),
    )
    assert changed.status_code == 200
    assert set(changed.json()) == {"status", "message"} and changed.json()["status"] == "ok"
    assert (await login(http, password=GOOD)).status_code == 401
    assert (await login(http, password="a-brand-new-password")).status_code == 200


async def test_password_change_keeps_this_session_and_signs_other_devices_out(http, adb):
    phone_token, phone_cookie = await sign_in(http, agent=FIREFOX)
    http.cookies.clear()
    laptop_token, laptop_cookie = await sign_in(http, agent=CHROME)

    changed = await http.post(
        "/api/auth/password",
        json={"current_password": GOOD, "new_password": "a-brand-new-password"},
        headers=bearer(laptop_token),
    )
    assert changed.status_code == 200

    # this device carries on...
    assert (await http.get("/api/auth/me", headers=bearer(laptop_token))).status_code == 200
    assert (await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={laptop_cookie}"})).status_code == 200
    # ...the other one is signed out, on both of its credentials
    assert (await http.get("/api/auth/me", headers=bearer(phone_token))).status_code == 401
    http.cookies.clear()
    assert (await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={phone_cookie}"})).status_code == 401
    assert await adb.audit_log.count_documents({"event": "password_changed"}) == 1


async def test_password_change_requires_the_current_password(http, user_token):
    response = await http.post(
        "/api/auth/password",
        json={"current_password": "wrong", "new_password": "a-brand-new-password"},
        headers=bearer(user_token),
    )
    assert response.status_code == 401


async def test_password_change_rejects_a_weak_new_password(http, user_token):
    response = await http.post(
        "/api/auth/password",
        json={"current_password": GOOD, "new_password": "short"},
        headers=bearer(user_token),
    )
    assert response.status_code == 400


async def test_password_change_requires_auth(http):
    response = await http.post(
        "/api/auth/password",
        json={"current_password": GOOD, "new_password": "a-brand-new-password"},
    )
    assert response.status_code == 401


async def test_password_change_is_audited(http, adb, user_token):
    await http.post(
        "/api/auth/password",
        json={"current_password": GOOD, "new_password": "a-brand-new-password"},
        headers=bearer(user_token),
    )
    assert await adb.audit_log.count_documents({"event": "password_changed"}) == 1


# --- sessions ("my devices") -------------------------------------------------------------------


async def test_sessions_lists_devices_and_marks_the_current_one(http):
    first_token, _ = await sign_in(http, agent=FIREFOX)
    http.cookies.clear()
    second_token, _ = await sign_in(http, agent=CHROME)

    response = await http.get("/api/auth/sessions", headers=bearer(second_token))
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    assert [i["current"] for i in items].count(True) == 1

    current = next(i for i in items if i["current"])
    other = next(i for i in items if not i["current"])
    assert current["device"]["browser"] == "Chrome 140"
    assert current["device"]["os"] == "Windows 10/11"
    assert other["device"]["browser"] == "Firefox 128"
    assert other["device"]["os"] == "Linux"
    assert set(current) == {"session_id", "current", "device", "created_at", "last_seen_at", "expires_at"}
    assert set(current["device"]) == {"user_agent", "browser", "os", "ip"}

    # from the other device's point of view the flag flips
    flipped = (await http.get("/api/auth/sessions", headers=bearer(first_token))).json()["items"]
    assert next(i for i in flipped if i["current"])["session_id"] == other["session_id"]


async def test_sessions_never_leak_a_token_or_a_hash(http, adb):
    token, cookie = await sign_in(http)
    await http.post("/api/auth/refresh")
    rotated = http.cookies["refresh_token"]
    text = (await http.get("/api/auth/sessions", headers=bearer(token))).text

    stored = await adb.sessions.find_one({})
    secrets = [
        cookie, rotated, hash_token(cookie), hash_token(rotated),
        stored["token_hash"], *stored["previous_token_hashes"],
    ]
    assert all(secret not in text for secret in secrets)
    assert "token_hash" not in text and "previous_token_hashes" not in text
    assert "token" not in " ".join(
        key for item in (await http.get("/api/auth/sessions", headers=bearer(token))).json()["items"]
        for key in item
    )


async def test_sessions_requires_auth(http):
    assert (await http.get("/api/auth/sessions")).status_code == 401


async def test_sessions_hides_revoked_ones(http):
    token, _ = await sign_in(http)
    http.cookies.clear()
    await sign_in(http)
    await http.post("/api/auth/logout")  # ends the second sign-in
    http.cookies.clear()
    await sign_in(http)
    items = (await http.get("/api/auth/sessions", headers=bearer(token))).json()["items"]
    assert len(items) == 2  # three sign-ins, one logged out


async def test_sessions_hides_expired_ones(http, adb):
    token, _ = await sign_in(http)
    http.cookies.clear()
    await sign_in(http)
    newest = await adb.sessions.find_one({}, sort=[("created_at", -1)])
    await adb.sessions.update_one(
        {"_id": newest["_id"]}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}}
    )
    items = (await http.get("/api/auth/sessions", headers=bearer(token))).json()["items"]
    assert len(items) == 1


async def test_a_user_only_sees_their_own_sessions(http):
    mine, _ = await sign_in(http, "a@test.com")
    http.cookies.clear()
    theirs, _ = await sign_in(http, "b@test.com")
    mine_items = (await http.get("/api/auth/sessions", headers=bearer(mine))).json()["items"]
    their_items = (await http.get("/api/auth/sessions", headers=bearer(theirs))).json()["items"]
    assert len(mine_items) == len(their_items) == 1
    assert mine_items[0]["session_id"] != their_items[0]["session_id"]


async def test_revoking_another_device_ends_it_at_once(http):
    phone_token, phone_cookie = await sign_in(http, agent=FIREFOX)
    http.cookies.clear()
    laptop_token, _ = await sign_in(http, agent=CHROME)

    items = (await http.get("/api/auth/sessions", headers=bearer(laptop_token))).json()["items"]
    phone = next(i for i in items if not i["current"])

    response = await http.delete(f"/api/auth/sessions/{phone['session_id']}", headers=bearer(laptop_token))
    assert response.status_code == 200
    assert response.json() == {"status": "revoked"}

    assert (await http.get("/api/auth/me", headers=bearer(phone_token))).status_code == 401
    http.cookies.clear()
    assert (await http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={phone_cookie}"})).status_code == 401
    assert (await http.get("/api/auth/me", headers=bearer(laptop_token))).status_code == 200
    after = (await http.get("/api/auth/sessions", headers=bearer(laptop_token))).json()["items"]
    assert len(after) == 1 and after[0]["current"] is True


async def test_revoking_the_current_session_signs_this_device_out(http):
    token, _ = await sign_in(http)
    current = (await http.get("/api/auth/sessions", headers=bearer(token))).json()["items"][0]
    response = await http.delete(f"/api/auth/sessions/{current['session_id']}", headers=bearer(token))
    assert response.status_code == 200
    assert (await http.get("/api/auth/me", headers=bearer(token))).status_code == 401
    assert (await http.post("/api/auth/refresh")).status_code == 401


async def test_another_users_session_id_is_404(http):
    mine, _ = await sign_in(http, "a@test.com")
    http.cookies.clear()
    theirs, _ = await sign_in(http, "b@test.com")
    their_session = (await http.get("/api/auth/sessions", headers=bearer(theirs))).json()["items"][0]

    response = await http.delete(f"/api/auth/sessions/{their_session['session_id']}", headers=bearer(mine))
    assert response.status_code == 404
    # ...and it did not work: their session is alive
    assert (await http.get("/api/auth/me", headers=bearer(theirs))).status_code == 200


@pytest.mark.parametrize("bad_id", ["nope", "123", str(ObjectId())])
async def test_unknown_or_malformed_session_ids_are_404(http, user_token, bad_id):
    response = await http.delete(f"/api/auth/sessions/{bad_id}", headers=bearer(user_token))
    assert response.status_code == 404


async def test_revoking_an_already_revoked_session_is_404(http):
    token, _ = await sign_in(http, agent=FIREFOX)
    http.cookies.clear()
    other, _ = await sign_in(http, agent=CHROME)
    items = (await http.get("/api/auth/sessions", headers=bearer(other))).json()["items"]
    target = next(i for i in items if not i["current"])["session_id"]
    assert (await http.delete(f"/api/auth/sessions/{target}", headers=bearer(other))).status_code == 200
    assert (await http.delete(f"/api/auth/sessions/{target}", headers=bearer(other))).status_code == 404
    assert token


async def test_session_routes_require_auth(http):
    assert (await http.delete(f"/api/auth/sessions/{ObjectId()}")).status_code == 401
    assert (await http.post("/api/auth/sessions/revoke-others")).status_code == 401


async def test_revoke_others_keeps_only_this_device(http):
    tokens = []
    for agent in (FIREFOX, CHROME, "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit Version/17.5 Mobile/15E148 Safari/604.1"):
        http.cookies.clear()
        token, _ = await sign_in(http, agent=agent)
        tokens.append(token)
    keeper = tokens[-1]

    response = await http.post("/api/auth/sessions/revoke-others", headers=bearer(keeper))
    assert response.status_code == 200
    assert response.json() == {"revoked": 2}

    assert (await http.get("/api/auth/me", headers=bearer(keeper))).status_code == 200
    for stale in tokens[:-1]:
        assert (await http.get("/api/auth/me", headers=bearer(stale))).status_code == 401
    items = (await http.get("/api/auth/sessions", headers=bearer(keeper))).json()["items"]
    assert len(items) == 1 and items[0]["current"] is True


async def test_revoke_others_with_a_single_session_is_zero(http, user_token):
    response = await http.post("/api/auth/sessions/revoke-others", headers=bearer(user_token))
    assert response.json() == {"revoked": 0}


async def test_revoke_others_does_not_touch_another_users_sessions(http):
    mine, _ = await sign_in(http, "a@test.com")
    http.cookies.clear()
    theirs, _ = await sign_in(http, "b@test.com")
    await http.post("/api/auth/sessions/revoke-others", headers=bearer(mine))
    assert (await http.get("/api/auth/me", headers=bearer(theirs))).status_code == 200


async def test_revoke_others_needs_a_token_tied_to_a_session(http, adb):
    from agentflow.auth.tokens import create_access_token

    await signup(http)
    user = await adb.users.find_one({"email": "a@test.com"})
    bare = create_access_token(str(user["_id"]), "user")  # no sid
    response = await http.post("/api/auth/sessions/revoke-others", headers=bearer(bare))
    assert response.status_code == 400


async def test_session_revocations_are_audited(http, adb):
    first, _ = await sign_in(http, agent=FIREFOX)
    http.cookies.clear()
    second, _ = await sign_in(http, agent=CHROME)
    items = (await http.get("/api/auth/sessions", headers=bearer(second))).json()["items"]
    target = next(i for i in items if not i["current"])["session_id"]
    await http.delete(f"/api/auth/sessions/{target}", headers=bearer(second))
    assert await adb.audit_log.count_documents({"event": "session_revoked", "session_id": target}) == 1
    assert first


async def test_a_token_minted_without_a_session_still_works_for_ordinary_routes(http, adb):
    from agentflow.auth.tokens import create_access_token

    await signup(http)
    user = await adb.users.find_one({"email": "a@test.com"})
    bare = create_access_token(str(user["_id"]), "user")
    me = await http.get("/api/auth/me", headers=bearer(bare))
    assert me.status_code == 200
    assert (await http.get("/api/auth/sessions", headers=bearer(bare))).json() == {"items": []}


# --- GET and PATCH /me ----------------------------------------------------------------------------


async def test_me_returns_profile_and_preferences_with_defaults(http, user_token):
    body = (await http.get("/api/auth/me", headers=bearer(user_token))).json()
    assert set(body) == {
        "user_id", "name", "email", "role", "is_active", "created_at", "profile", "preferences",
    }
    assert body["profile"] == {"home": None, "phone": None}
    assert body["preferences"] == {
        "currency": "INR", "interests": [], "default_travellers": 2, "default_budget": None,
    }


async def test_patch_me_updates_name_profile_and_preferences(http, user_token, adb):
    response = await http.patch(
        "/api/auth/me",
        headers=bearer(user_token),
        json={
            "name": "  Asha Rao ",
            "profile": {"home": {"city": "Delhi", "iata": "del", "country_code": "in"}, "phone": "+91 98765 43210"},
            "preferences": {
                "currency": "USD", "interests": ["beaches", "Food"],
                "default_travellers": 2, "default_budget": 60000,
            },
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Asha Rao"
    assert body["profile"]["home"] == {"city": "Delhi", "iata": "DEL", "country_code": "IN"}
    assert body["profile"]["phone"] == "+91 98765 43210"
    assert body["preferences"] == {
        "currency": "USD", "interests": ["Beaches", "Food"],
        "default_travellers": 2, "default_budget": 60000,
    }
    # it is stored, and GET /me agrees
    assert (await http.get("/api/auth/me", headers=bearer(user_token))).json() == body
    stored = await adb.users.find_one({"email": "a@test.com"})
    assert stored["name"] == "Asha Rao"
    assert stored["profile"]["home"]["iata"] == "DEL"


async def test_patch_me_is_partial(http, user_token):
    await http.patch(
        "/api/auth/me", headers=bearer(user_token),
        json={"preferences": {"currency": "EUR", "interests": ["Nature"]}},
    )
    body = (await http.patch(
        "/api/auth/me", headers=bearer(user_token), json={"preferences": {"default_travellers": 3}}
    )).json()
    assert body["preferences"]["currency"] == "EUR"
    assert body["preferences"]["interests"] == ["Nature"]
    assert body["preferences"]["default_travellers"] == 3


async def test_patch_me_can_clear_home_and_phone(http, user_token):
    await http.patch(
        "/api/auth/me", headers=bearer(user_token),
        json={"profile": {"home": {"city": "Delhi", "iata": "DEL"}, "phone": "+91 98765 43210"}},
    )
    body = (await http.patch(
        "/api/auth/me", headers=bearer(user_token), json={"profile": {"home": None, "phone": None}}
    )).json()
    assert body["profile"] == {"home": None, "phone": None}


async def test_patch_me_with_an_empty_body_changes_nothing(http, user_token, adb):
    response = await http.patch("/api/auth/me", headers=bearer(user_token), json={})
    assert response.status_code == 200
    assert await adb.audit_log.count_documents({"event": "profile_updated"}) == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"profile": {"home": {"city": "Delhi", "iata": "DE"}}},
        {"profile": {"home": {"city": "Delhi", "iata": "DELH"}}},
        {"profile": {"home": {"city": "Delhi", "iata": "D3L"}}},
        {"profile": {"home": {"city": "", "iata": "DEL"}}},
        {"profile": {"home": {"city": "Delhi", "iata": "DEL", "country_code": "IND"}}},
        {"profile": {"phone": "call me"}},
        {"preferences": {"currency": "JPY"}},
        {"preferences": {"currency": "inr"}},
        {"preferences": {"interests": ["Skydiving"]}},
        {"preferences": {"interests": "Beaches"}},
        {"preferences": {"default_travellers": 0}},
        {"preferences": {"default_travellers": 10}},
        {"preferences": {"default_budget": -1}},
        {"preferences": {"default_budget": "lots"}},
        {"name": ""},
        {"name": "x" * 101},
    ],
)
async def test_patch_me_validation_returns_422_and_changes_nothing(http, user_token, payload):
    before = (await http.get("/api/auth/me", headers=bearer(user_token))).json()
    response = await http.patch("/api/auth/me", headers=bearer(user_token), json=payload)
    assert response.status_code == 422
    assert (await http.get("/api/auth/me", headers=bearer(user_token))).json() == before


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "evil@x.com"},
        {"role": "admin"},
        {"is_active": False},
        {"user_id": "000000000000000000000000"},
        {"password_hash": "x"},
        {"profile": {"home": None, "role": "admin"}},
        {"preferences": {"role": "admin"}},
    ],
)
async def test_patch_me_cannot_change_email_role_or_anything_else(http, user_token, adb, payload):
    response = await http.patch("/api/auth/me", headers=bearer(user_token), json=payload)
    assert response.status_code == 422
    stored = await adb.users.find_one({"email": "a@test.com"})
    assert stored["role"] == "user"
    assert stored["status"] == "active"


async def test_patch_me_requires_auth(http):
    assert (await http.patch("/api/auth/me", json={"name": "x"})).status_code == 401


async def test_patch_me_is_audited_with_field_names_not_values(http, user_token, adb):
    await http.patch(
        "/api/auth/me", headers=bearer(user_token),
        json={"name": "Asha", "profile": {"phone": "+91 98765 43210"}, "preferences": {"default_budget": 12345}},
    )
    entry = await adb.audit_log.find_one({"event": "profile_updated"})
    assert entry["detail"] == "name, profile.phone, preferences.default_budget"
    assert "98765" not in str(entry) and "12345" not in str(entry)
    assert entry["user_id"] and entry["session_id"]


async def test_patch_me_leaves_sessions_alone(http, user_token):
    await http.patch("/api/auth/me", headers=bearer(user_token), json={"name": "New"})
    assert (await http.get("/api/auth/me", headers=bearer(user_token))).status_code == 200


async def test_one_user_cannot_change_another_users_profile(http):
    mine, _ = await sign_in(http, "a@test.com")
    http.cookies.clear()
    theirs, _ = await sign_in(http, "b@test.com")
    await http.patch("/api/auth/me", headers=bearer(mine), json={"name": "Changed"})
    assert (await http.get("/api/auth/me", headers=bearer(theirs))).json()["name"] == "A"
