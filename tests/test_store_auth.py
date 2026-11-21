from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from accounts.services import set_role
from store.models import CustomerSession
from tests.conftest_store import PASSWORD, address, customer_client, register


def bearer(token):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


def login(identifier, password=PASSWORD):
    return APIClient().post("/api/store/auth/login", {"username": identifier, "password": password}, format="json")


def test_register_returns_session():
    r = register(username="Priya_s", email="P@X.com")
    assert r.status_code == 201, r.json()
    b = r.json()
    assert b["token"]
    assert b["user"]["username"] == "priya_s"
    assert b["user"]["email"] == "p@x.com"
    assert b["user"]["displayName"] == "Priya S"
    assert b["profile"]["displayName"] == "Priya S"
    assert set(b["user"]) == {"id", "username", "email", "phone", "displayName"}
    assert User.objects.get(email="p@x.com").role is None


def test_username_and_email_are_case_insensitive():
    assert register(username="Priya", email="A@X.com").status_code == 201
    r = register(username="priya ", email="new@x.com")
    assert r.status_code == 400 and "username" in r.json()["fields"]
    r = register(username="other", email="a@x.com")
    assert r.status_code == 400 and "email" in r.json()["fields"]
    assert login(" PRIYA ").status_code == 200
    assert login("A@x.com").status_code == 200


def test_register_rules():
    for bad in ["ab", "bad name!", "x" * 31]:
        r = register(username=bad, email=f"{len(bad)}@x.com")
        assert r.status_code == 400 and "username" in r.json()["fields"], bad
    r = register(username="okname", email="ok@x.com", password="12345678")
    assert r.status_code == 400 and "password" in r.json()["fields"]
    r = register(username="okname", email="not-an-email")
    assert r.status_code == 400 and "email" in r.json()["fields"]


def test_login_wrong_password():
    register()
    r = login("priya", "wrong-password")
    assert r.status_code == 401
    assert r.json()["error"] == "Incorrect username or password."
    assert login("nobody").status_code == 401


def test_login_returns_session():
    register()
    r = login("priya")
    assert r.status_code == 200
    assert set(r.json()) >= {"token", "user", "profile"}


def test_staff_cannot_sign_in_to_store(make_user):
    make_user(role="editor", email="ed@x.com", password=PASSWORD, username="editor1")
    r = login("ed@x.com")
    assert r.status_code == 403
    assert r.json()["error"] == "Use a customer account to shop."
    assert login("ed@x.com", "wrong").status_code == 401


def test_me_and_logout():
    client, _ = customer_client()
    r = client.get("/api/store/auth/me")
    assert r.status_code == 200 and set(r.json()) == {"user", "profile"}
    assert client.post("/api/store/auth/logout", {}, format="json").status_code == 200
    assert client.get("/api/store/auth/me").status_code == 401


def test_me_without_token_401():
    r = APIClient().get("/api/store/auth/me")
    assert r.status_code == 401 and r.json()["error"]


def test_expired_session_rejected():
    client, _ = customer_client()
    CustomerSession.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get("/api/store/auth/me").status_code == 401


def test_token_stored_hashed():
    _, body = customer_client()
    assert not CustomerSession.objects.filter(token_hash=body["token"]).exists()
    assert CustomerSession.objects.count() == 1


def test_admin_jwt_not_accepted_on_store(make_user):
    staff = make_user(role="admin")
    token = str(RefreshToken.for_user(staff).access_token)
    assert bearer(token).get("/api/store/auth/me").status_code == 401


def test_store_token_not_accepted_on_admin():
    client, _ = customer_client()
    assert client.get("/api/admin/products").status_code == 401


def test_promoted_customer_loses_store_sessions(make_user):
    client, body = customer_client()
    customer = User.objects.get(pk=body["user"]["id"])
    set_role(make_user(role="admin"), customer, "editor")
    assert client.get("/api/store/auth/me").status_code == 401
    assert not CustomerSession.objects.filter(user=customer).exists()


def test_role_set_directly_is_refused_on_next_request():
    client, body = customer_client()
    User.objects.filter(pk=body["user"]["id"]).update(role="fulfillment")
    assert client.get("/api/store/auth/me").status_code == 401


def test_inactive_customer_refused():
    client, body = customer_client()
    User.objects.filter(pk=body["user"]["id"]).update(is_active=False)
    assert client.get("/api/store/auth/me").status_code == 401


def test_profile_patch_merges_known_keys():
    client, body = customer_client()
    r = client.patch(
        "/api/store/me/profile",
        {"displayName": "Priya Sharma", "phone": "9876543210", "addresses": [address()], "wishlist": ["p1", "p2"], "role": "admin"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    p = r.json()
    assert p["displayName"] == "Priya Sharma" and p["phone"] == "9876543210" and p["wishlist"] == ["p1", "p2"]
    assert p["addresses"][0]["id"] and p["addresses"][0]["pincode"] == "682001"
    assert User.objects.get(pk=body["user"]["id"]).role is None
    r = client.patch("/api/store/me/profile", {"wishlist": []}, format="json")
    assert r.json()["displayName"] == "Priya Sharma" and r.json()["wishlist"] == []
    assert client.get("/api/store/auth/me").json()["profile"]["displayName"] == "Priya Sharma"


def test_profile_keeps_address_ids():
    client, _ = customer_client()
    r = client.patch("/api/store/me/profile", {"addresses": [address(id="home1", label="Home")]}, format="json")
    assert r.json()["addresses"][0]["id"] == "home1" and r.json()["addresses"][0]["label"] == "Home"


def test_profile_limits():
    client, _ = customer_client()
    assert client.patch("/api/store/me/profile", {"addresses": [address()] * 11}, format="json").status_code == 400
    bad = address()
    del bad["pincode"]
    assert client.patch("/api/store/me/profile", {"addresses": [bad]}, format="json").status_code == 400
    r = client.patch("/api/store/me/profile", {"addresses": [address(pincode="12")]}, format="json")
    assert r.status_code == 400 and "PIN" in r.json()["error"]
    many = [f"p{i}" for i in range(201)]
    assert client.patch("/api/store/me/profile", {"wishlist": many}, format="json").status_code == 400
    assert client.patch("/api/store/me/profile", ["not", "an", "object"], format="json").status_code == 400


def test_resend_verification_ok():
    client, _ = customer_client()
    assert client.post("/api/store/auth/resend-verification", {}, format="json").json() == {"ok": True}


def test_login_throttled():
    register()
    codes = [login("priya", "wrong").status_code for _ in range(6)]
    assert codes[-1] == 429
    assert login("priya", "wrong").json()["code"] == "throttled"
