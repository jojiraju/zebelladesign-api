import pytest

from accounts.models import User
from accounts.services import set_role


def test_list_shape(api_as, make_user):
    make_user(email="cust@example.com", name="Cust")
    r = api_as("admin").get("/api/admin/users", {"q": "cust@"})
    assert r.status_code == 200
    assert list(r.data) == ["users"]
    u = r.data["users"][0]
    assert set(u) == {"uid", "email", "name", "verified", "createdAt", "lastSignIn", "role"}
    assert u["createdAt"].endswith("Z") or "+" in u["createdAt"]
    assert u["lastSignIn"] is None


def test_search_matches_email_or_name(api_as, make_user):
    make_user(email="zed@example.com", name="Priya")
    make_user(email="other@example.com", name="Noor")
    client = api_as("admin")
    assert [u["email"] for u in client.get("/api/admin/users", {"q": "PRIYA"}).data["users"]] == ["zed@example.com"]
    assert [u["email"] for u in client.get("/api/admin/users", {"q": "zed@"}).data["users"]] == ["zed@example.com"]


def test_grant_and_remove_role(api_as, make_user):
    target = make_user(email="t@example.com")
    client = api_as("admin")
    assert client.post("/api/admin/users", {"uid": str(target.pk), "role": "editor"}).status_code == 200
    target.refresh_from_db()
    assert target.role == "editor"
    assert client.post("/api/admin/users", {"uid": str(target.pk), "role": None}).status_code == 200
    target.refresh_from_db()
    assert target.role is None


def test_invalid_role_is_400(api_as, make_user):
    target = make_user()
    r = api_as("admin").post("/api/admin/users", {"uid": str(target.pk), "role": "owner"})
    assert r.status_code == 400


@pytest.mark.parametrize("uid", ["not-a-uuid", "7b1f3a52-0000-4000-8000-000000000000"])
def test_unknown_user_is_404(api_as, uid):
    assert api_as("admin").post("/api/admin/users", {"uid": uid, "role": None}).status_code == 404


def test_admin_cannot_remove_own_role(api_as, make_user):
    me = make_user(role="admin")
    other = make_user(role="admin")
    r = api_as(user=me).post("/api/admin/users", {"uid": str(me.pk), "role": None})
    assert r.status_code == 400
    me.refresh_from_db()
    assert me.role == "admin" and other.role == "admin"


def test_last_admin_cannot_be_removed(make_user):
    from rest_framework.exceptions import ValidationError

    only = make_user(role="admin")
    actor = make_user(role="editor")
    with pytest.raises(ValidationError):
        set_role(actor, only, None)
    only.refresh_from_db()
    assert only.role == "admin"


def test_editor_cannot_list_or_change(api_as, make_user):
    client = api_as("editor")
    target = make_user()
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", {"uid": str(target.pk), "role": "admin"}).status_code == 403


def test_fulfillment_can_list_but_not_change(api_as, make_user):
    client = api_as("fulfillment")
    target = make_user()
    assert client.get("/api/admin/users").status_code == 200
    assert client.post("/api/admin/users", {"uid": str(target.pk), "role": "admin"}).status_code == 403
    assert User.objects.get(pk=target.pk).role is None
