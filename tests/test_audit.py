from datetime import timedelta

import pytest
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.service import record


def test_record_stores_actor(make_user):
    u = make_user(role="admin", email="a@x.com")
    record(u, "product.update", "p1", {"name": "x"})
    log = AuditLog.objects.get()
    assert (log.actor, log.actor_email, log.action, log.target, log.detail) == (str(u.pk), "a@x.com", "product.update", "p1", {"name": "x"})


def test_rollback_removes_entry(make_user):
    u = make_user(role="admin")
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            record(u, "x", "y")
            raise RuntimeError
    assert AuditLog.objects.count() == 0


def test_list_is_newest_first_with_expected_fields(api_as, make_user):
    u = make_user(role="admin", email="a@x.com")
    record(u, "first", "t")
    record(u, "second", "t")
    AuditLog.objects.filter(action="first").update(created_at=timezone.now() - timedelta(minutes=1))
    r = api_as(user=u).get("/api/admin/audit-logs")
    assert r.status_code == 200
    assert r.data["count"] == 2
    assert [x["action"] for x in r.data["results"]] == ["second", "first"]
    row = r.data["results"][0]
    assert set(row) == {"id", "actor", "actorEmail", "action", "target", "detail", "createdAt"}
    assert row["actorEmail"] == "a@x.com"
    assert isinstance(row["createdAt"], int)


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_log_cannot_be_changed(api_as, method):
    assert getattr(api_as("admin"), method)("/api/admin/audit-logs", {}).status_code == 405


def test_only_audit_permission_can_read(api_as):
    assert api_as("editor").get("/api/admin/audit-logs").status_code == 403
    assert api_as("fulfillment").get("/api/admin/audit-logs").status_code == 403


def test_role_change_is_audited(api_as, make_user):
    target = make_user()
    api_as("admin").post("/api/admin/users", {"uid": str(target.pk), "role": "editor"})
    log = AuditLog.objects.get(action="user.role")
    assert log.target == str(target.pk)
    assert log.detail == {"role": "editor"}
    assert User.objects.get(pk=target.pk).role == "editor"
