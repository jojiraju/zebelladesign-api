import pytest

from audit.models import AuditLog

URL = "/api/admin/coupons"
BASE = {"code": "save10", "type": "percent", "value": 10, "minOrder": None, "maxDiscount": None, "startsAt": None, "endsAt": None, "usageLimit": None, "perUserLimit": None, "productIds": [], "collectionIds": [], "active": True}


@pytest.fixture
def editor(api_as):
    return api_as("editor")


def test_create_uppercases_code_and_ignores_used_count(editor):
    r = editor.post(URL, {**BASE, "usedCount": 99})
    assert r.status_code == 201, r.data
    assert r.data["code"] == "SAVE10"
    assert r.data["usedCount"] == 0
    assert isinstance(r.data["id"], str)


def test_patch_cannot_change_used_count(editor):
    cid = editor.post(URL, BASE).data["id"]
    assert editor.patch(f"{URL}/{cid}", {"usedCount": 5}).data["usedCount"] == 0


def test_duplicate_code_rejected_in_any_case(editor):
    editor.post(URL, BASE)
    r = editor.post(URL, {**BASE, "code": "SAVE10"})
    assert r.status_code == 400
    assert "SAVE10" in r.data["message"]


def test_editing_keeps_own_code(editor):
    cid = editor.post(URL, BASE).data["id"]
    assert editor.patch(f"{URL}/{cid}", {"code": "save10", "active": False}).status_code == 200


def test_lists_and_times_round_trip(editor):
    r = editor.post(URL, {**BASE, "productIds": ["p1"], "collectionIds": ["c1"], "startsAt": 1762500000000, "minOrder": 50000})
    assert r.data["productIds"] == ["p1"]
    assert r.data["collectionIds"] == ["c1"]
    assert r.data["startsAt"] == 1762500000000
    assert r.data["minOrder"] == 50000
    assert r.data["maxDiscount"] is None


@pytest.mark.parametrize("patch", [{"type": "percent", "value": 0}, {"type": "percent", "value": 101}, {"type": "fixed", "value": -1}, {"type": "bogus"}])
def test_invalid_discounts_rejected(editor, patch):
    assert editor.post(URL, {**BASE, **patch}).status_code == 400


def test_audited(editor):
    editor.post(URL, BASE)
    assert AuditLog.objects.filter(action="coupons.create").exists()


def test_permissions(api_as):
    assert api_as("fulfillment").get(URL).status_code == 403
    assert api_as("editor").get(URL).status_code == 200
