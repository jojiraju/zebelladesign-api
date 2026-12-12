from datetime import timedelta

import pytest
from django.utils import timezone

from audit.models import AuditLog
from catalog.models import InventoryMovement, Variant
from tests.conftest_catalog import product_body

URL = "/api/admin/inventory"


@pytest.fixture
def pid(api_as):
    return api_as("editor").post("/api/admin/products", product_body()).data["id"]


@pytest.fixture
def staff(api_as, make_user):
    return api_as(user=make_user(role="fulfillment", email="d@x.com"))


def body(pid, **over):
    return {"productId": pid, "variantId": "m", "delta": 5, "reason": "New delivery", **over}


def test_adjust_adds_stock_and_logs(staff, pid):
    r = staff.post(URL, body(pid))
    assert r.status_code == 200, r.data
    assert Variant.objects.get(product_id=pid, key="m").stock == 10
    m = InventoryMovement.objects.filter(product_id=pid).first()
    assert (m.delta, m.reason, m.actor) == (5, "New delivery", "d@x.com")
    log = AuditLog.objects.get(action="inventory.adjust")
    assert log.target == pid and log.detail == {"variantId": "m", "delta": 5}


def test_cannot_fall_below_reserved(staff, pid):
    Variant.objects.filter(product_id=pid, key="m").update(reserved=2)
    moves = InventoryMovement.objects.count()
    r = staff.post(URL, body(pid, delta=-4))
    assert r.status_code == 400
    assert Variant.objects.get(product_id=pid, key="m").stock == 5
    assert InventoryMovement.objects.count() == moves
    assert staff.post(URL, body(pid, delta=-3)).status_code == 200


def test_unknown_targets_are_404(staff, pid):
    assert staff.post(URL, body(pid, variantId="xx")).status_code == 404
    assert staff.post(URL, body("7b1f3a52-0000-4000-8000-000000000000")).status_code == 404


@pytest.mark.parametrize("over", [{"reason": "x"}, {"reason": "   "}, {"delta": 0}, {"delta": "abc"}, {"delta": 1.5}, {"delta": True}])
def test_bad_input_is_400(staff, pid, over):
    assert staff.post(URL, body(pid, **over)).status_code == 400


def test_movements_newest_first_and_scoped(staff, api_as, pid):
    other = api_as("editor").post("/api/admin/products", product_body(slug="other", name="Other", sku="ZB-OTHER")).data["id"]
    InventoryMovement.objects.filter(product_id=pid).update(created_at=timezone.now() - timedelta(minutes=2))
    staff.post(URL, body(pid, delta=1))
    InventoryMovement.objects.filter(product_id=pid, delta=1).update(created_at=timezone.now() - timedelta(minutes=1))
    staff.post(URL, body(pid, delta=2))
    r = staff.get(f"{URL}/movements", {"productId": pid})
    assert r.status_code == 200
    assert [m["delta"] for m in r.data["results"]] == [2, 1, 5]
    assert r.data["results"][0]["variantId"] == "m"
    assert set(r.data["results"][0]) >= {"id", "productId", "variantId", "delta", "reason", "orderId", "actor", "createdAt"}
    assert other not in {m["productId"] for m in r.data["results"]}


def test_permissions(api_as, pid):
    editor = api_as("editor")
    assert editor.post(URL, body(pid)).status_code == 403
    assert editor.get(f"{URL}/movements").status_code == 403
