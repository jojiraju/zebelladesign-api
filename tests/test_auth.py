from io import StringIO

import pytest
from django.core.management import call_command

from accounts.models import User
from accounts.permissions import can

PW = "correct-horse-battery"


def login(anon, email, password=PW):
    return anon.post("/api/auth/login", {"email": email, "password": password})


def bearer(anon, token):
    anon.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")


def test_login_returns_tokens_and_user(anon, make_user):
    make_user(role="editor", email="ed@example.com", name="Ed")
    r = login(anon, "ed@example.com")
    assert r.status_code == 200
    assert r.data["token"] and r.data["refresh"]
    user = r.data["user"]
    assert user["email"] == "ed@example.com"
    assert user["name"] == "Ed"
    assert user["role"] == "editor"
    assert user["uid"] == user["id"]
    assert isinstance(user["uid"], str)


def test_wrong_password_is_401_with_message(anon, make_user):
    make_user(email="a@example.com")
    r = login(anon, "a@example.com", "wrong")
    assert r.status_code == 401
    assert r.data["message"] == "Incorrect email or password."


def test_unknown_email_gets_same_message(anon):
    r = login(anon, "nobody@example.com")
    assert r.status_code == 401
    assert r.data["message"] == "Incorrect email or password."


def test_missing_fields_are_400(anon):
    assert anon.post("/api/auth/login", {}).status_code == 400


def test_email_is_case_insensitive(anon, make_user):
    make_user(email="admin@x.com")
    assert login(anon, "Admin@X.com").status_code == 200


def test_stored_email_is_lowercase(make_user):
    assert make_user(email="MiXeD@X.com").email == "mixed@x.com"


def test_login_updates_last_login(anon, make_user):
    u = make_user(email="a@example.com")
    assert u.last_login is None
    login(anon, "a@example.com")
    u.refresh_from_db()
    assert u.last_login is not None


def test_sixth_attempt_in_a_minute_is_throttled(anon, make_user):
    make_user(email="a@example.com")
    codes = [login(anon, "a@example.com", "bad").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5
    assert codes[5] == 429


def test_refresh_rotates_and_old_token_fails(anon, make_user):
    make_user(email="a@example.com")
    first = login(anon, "a@example.com").data["refresh"]
    r = anon.post("/api/auth/refresh", {"refresh": first})
    assert r.status_code == 200
    assert r.data["token"] and r.data["refresh"] != first
    assert anon.post("/api/auth/refresh", {"refresh": first}).status_code == 401


def test_logout_blacklists_refresh(anon, make_user):
    make_user(email="a@example.com")
    refresh = login(anon, "a@example.com").data["refresh"]
    assert anon.post("/api/auth/logout", {"refresh": refresh}).status_code == 200
    assert anon.post("/api/auth/refresh", {"refresh": refresh}).status_code == 401


def test_logout_with_bad_token_still_succeeds(anon):
    assert anon.post("/api/auth/logout", {"refresh": "garbage"}).status_code == 200


def test_login_ignores_a_stale_auth_header(anon, make_user):
    make_user(email="a@example.com")
    bearer(anon, "garbage")
    assert login(anon, "a@example.com").status_code == 200


def test_me_reflects_role_change_without_new_login(anon, make_user):
    u = make_user(role="editor", email="a@example.com")
    bearer(anon, login(anon, "a@example.com").data["token"])
    assert anon.get("/api/auth/me").data["role"] == "editor"
    User.objects.filter(pk=u.pk).update(role="fulfillment")
    assert anon.get("/api/auth/me").data["role"] == "fulfillment"


def test_me_requires_login(anon):
    assert anon.get("/api/auth/me").status_code == 401


def test_customer_can_log_in_but_not_use_admin_endpoints(anon, make_user):
    make_user(email="c@example.com")
    r = login(anon, "c@example.com")
    assert r.status_code == 200
    assert r.data["user"]["role"] is None
    bearer(anon, r.data["token"])
    assert anon.get("/api/admin/users").status_code == 403


def test_inactive_user_cannot_log_in(anon, make_user):
    make_user(email="a@example.com", is_active=False)
    assert login(anon, "a@example.com").status_code == 401


@pytest.mark.parametrize(
    "role,perm,expected",
    [
        ("admin", "roles:manage", True),
        ("editor", "catalog:write", True),
        ("editor", "orders:fulfil", False),
        ("editor", "orders:read", True),
        ("fulfillment", "inventory:write", True),
        ("fulfillment", "orders:refund", False),
        ("fulfillment", "customers:read", True),
        (None, "orders:read", False),
        ("unknown", "orders:read", False),
    ],
)
def test_can(role, perm, expected):
    assert can(role, perm) is expected


def test_create_admin_command():
    call_command("create_admin", "--email", "Boss@X.com", "--password", PW, "--name", "Boss", stdout=StringIO())
    u = User.objects.get(email="boss@x.com")
    assert u.role == "admin"
    assert u.check_password(PW)


def test_create_admin_promotes_existing_user(make_user):
    make_user(email="a@x.com")
    call_command("create_admin", "--email", "a@x.com", "--password", PW, stdout=StringIO())
    assert User.objects.get(email="a@x.com").role == "admin"
