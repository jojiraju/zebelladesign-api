from rest_framework.test import APIClient

from accounts.models import User
from store.cart import remove_lines
from store.models import Cart
from tests.conftest_store import customer_client

ITEMS = [{"productId": "p1", "variantId": "m", "quantity": 2}, {"productId": "p2", "variantId": "l", "quantity": 1}]


def test_cart_round_trip():
    client, _ = customer_client()
    assert client.get("/api/store/cart").json() == {"items": [], "couponCode": ""}
    r = client.put("/api/store/cart", {"items": ITEMS, "couponCode": " welcome10 "}, format="json")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert client.get("/api/store/cart").json() == {"items": ITEMS, "couponCode": "WELCOME10"}


def test_cart_put_without_coupon_clears_it():
    client, _ = customer_client()
    client.put("/api/store/cart", {"items": ITEMS, "couponCode": "X"}, format="json")
    client.put("/api/store/cart", {"items": []}, format="json")
    assert client.get("/api/store/cart").json() == {"items": [], "couponCode": ""}


def test_cart_requires_sign_in():
    assert APIClient().get("/api/store/cart").status_code == 401
    assert APIClient().put("/api/store/cart", {"items": []}, format="json").status_code == 401


def test_cart_is_per_customer():
    a, _ = customer_client()
    b, _ = customer_client(username="other", email="other@x.com")
    a.put("/api/store/cart", {"items": ITEMS}, format="json")
    assert b.get("/api/store/cart").json()["items"] == []


def test_cart_rejects_malformed_items():
    client, _ = customer_client()
    for items in ["x", [{"productId": "p1"}], [{"productId": "p1", "variantId": "m", "quantity": "2"}], ITEMS * 26]:
        r = client.put("/api/store/cart", {"items": items}, format="json")
        assert r.status_code == 400 and r.json()["error"], items
    assert client.put("/api/store/cart", {"items": [], "couponCode": "x" * 61}, format="json").status_code == 400
    assert client.put("/api/store/cart", ["no"], format="json").status_code == 400


def test_remove_lines_keeps_other_lines():
    client, body = customer_client()
    client.put("/api/store/cart", {"items": ITEMS + [{"productId": "p3", "variantId": "m", "quantity": 1}]}, format="json")
    user = User.objects.get(pk=body["user"]["id"])
    remove_lines(user, [{"productId": "p1", "variantId": "m", "quantity": 1}, {"productId": "p3", "variantId": "m", "quantity": 4}])
    assert Cart.objects.get(user=user).items == [{"productId": "p1", "variantId": "m", "quantity": 1}, {"productId": "p2", "variantId": "l", "quantity": 1}]


def test_remove_lines_without_cart_is_harmless():
    _, body = customer_client()
    remove_lines(User.objects.get(pk=body["user"]["id"]), ITEMS)
