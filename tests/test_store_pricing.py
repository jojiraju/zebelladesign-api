"""Golden cases ported one-for-one from zebelladesign-web src/lib/commerce/*.test.ts."""
from store.pricing import (
    MAX_QTY_PER_LINE,
    ShippingMethod,
    build_quote,
    effective_price,
    evaluate_coupon,
    shipping_fee,
    tax_contained,
    validate_cart_line,
)

NOW = 1_700_000_000_000
METHOD = ShippingMethod("std", "Standard", 9900, 600000, "5 days")
TAX = 5


def variant(**over):
    return {"id": "m-ivory", "sku": "ZB-001-M-IVORY", "size": "M", "color": "Ivory", "stock": 5, "reserved": 0, **over}


def product(**over):
    return {
        "id": "p1", "slug": "ivory-kurta", "name": "Ivory Kurta Set", "sku": "ZB-001", "description": "d",
        "categoryId": "c1", "categorySlug": "kurta-sets", "collectionIds": ["col1"], "images": [{"url": "/x.jpg"}],
        "price": 500000, "salePrice": None,
        "variants": [variant(), variant(id="l-ivory", size="L", sku="ZB-001-L-IVORY")],
        "lowStockThreshold": 2, "status": "published", "featured": False, "newArrival": False, "bestSeller": False, "soldCount": 0,
        **over,
    }


def coupon(**over):
    return {"id": "cp1", "code": "WELCOME10", "type": "percent", "value": 10, "usedCount": 0, "active": True, **over}


def map_of(*ps):
    return {p["id"]: p for p in ps}


def item(quantity=1, variant_id="m-ivory", product_id="p1"):
    return {"productId": product_id, "variantId": variant_id, "quantity": quantity}


# ---- pricing.test.ts: product pricing ----

def test_uses_the_sale_price_only_when_it_is_genuinely_lower():
    assert effective_price(product(price=1000, salePrice=800)) == 800
    assert effective_price(product(price=1000, salePrice=1200)) == 1000
    assert effective_price(product(price=1000, salePrice=None)) == 1000
    assert effective_price(product(price=1000, salePrice=0)) == 1000


def test_extracts_gst_contained_in_an_inclusive_price():
    assert tax_contained(10500, 5) == 500
    assert tax_contained(10500, 0) == 0


# ---- pricing.test.ts: order total calculation ----

def test_sums_lines_applies_shipping_below_the_free_threshold():
    q = build_quote([item(2)], products=map_of(product(price=200000, salePrice=150000)), shipping_method=METHOD, tax_percent=TAX)
    assert q["subtotal"] == 300000
    assert q["shipping"] == 9900
    assert q["total"] == 309900
    assert q["valid"] is True
    assert q["freeShippingRemaining"] == 300000


def test_gives_free_shipping_at_the_threshold():
    q = build_quote([item(2)], products=map_of(product(price=300000)), shipping_method=METHOD, tax_percent=TAX)
    assert q["shipping"] == 0
    assert q["total"] == 600000


def test_applies_a_coupon_before_shipping_and_never_goes_negative():
    q = build_quote(
        [item(1)], products=map_of(product(price=100000)), coupon=coupon(type="fixed", value=999999), coupon_code="WELCOME10",
        shipping_method=METHOD, tax_percent=TAX, now=NOW,
    )
    assert q["discount"] == 100000
    assert q["total"] == 9900


def test_surfaces_a_coupon_error_without_discounting():
    q = build_quote([item(1)], products=map_of(product()), coupon=coupon(active=False), coupon_code="WELCOME10", shipping_method=METHOD, tax_percent=TAX)
    assert q["discount"] == 0
    assert q["couponError"]


def test_marks_the_quote_invalid_when_a_line_cannot_be_fulfilled():
    q = build_quote([item(99)], products=map_of(product()), shipping_method=METHOD, tax_percent=TAX)
    assert q["valid"] is False
    assert q["lines"][0]["issue"]
    assert q["subtotal"] == 0


def test_treats_unknown_or_unpublished_products_as_unavailable():
    assert build_quote([item(1, "x", "ghost")], products={}, shipping_method=METHOD, tax_percent=TAX)["valid"] is False
    assert build_quote([item(1)], products=map_of(product(status="draft")), shipping_method=METHOD, tax_percent=TAX)["valid"] is False


def test_charges_no_shipping_for_an_empty_bag():
    assert build_quote([], products={}, shipping_method=METHOD, tax_percent=TAX)["total"] == 0
    assert shipping_fee(None, 100) == 0


def test_quote_carries_line_details_and_tax():
    q = build_quote([item(1)], products=map_of(product(price=105000)), shipping_method=METHOD, tax_percent=TAX)
    line = q["lines"][0]
    assert (line["unitPrice"], line["listPrice"], line["lineTotal"], line["available"]) == (105000, 105000, 105000, 5)
    assert (line["size"], line["color"], line["image"], line["sku"]) == ("M", "Ivory", "/x.jpg", "ZB-001-M-IVORY")
    assert q["taxIncluded"] == 5000


# ---- coupons.test.ts ----

def line(**over):
    return {
        "productId": "p1", "variantId": "v", "slug": "s", "name": "n", "sku": "k", "quantity": 1,
        "unitPrice": 100000, "listPrice": 100000, "lineTotal": 100000, "collectionIds": ["col1"], "available": 5, **over,
    }


def ev(c, lines, now=NOW, **kw):
    return evaluate_coupon(c, lines, now=now, **kw)


def test_applies_percent_discounts():
    assert ev(coupon(), [line()])["discount"] == 10000


def test_applies_fixed_discounts_capped_at_the_eligible_total():
    assert ev(coupon(type="fixed", value=30000), [line()])["discount"] == 30000
    assert ev(coupon(type="fixed", value=999999), [line()])["discount"] == 100000


def test_honours_max_discount():
    assert ev(coupon(value=50, maxDiscount=20000), [line()])["discount"] == 20000


def test_rejects_inactive_not_yet_started_and_expired_coupons():
    assert ev(coupon(active=False), [line()])["error"] == "This coupon code is not valid."
    assert ev(coupon(startsAt=NOW + 1), [line()])["error"] == "This coupon is not active yet."
    assert ev(coupon(endsAt=NOW - 1), [line()])["error"] == "This coupon has expired."


def test_enforces_global_and_per_user_usage_limits():
    assert ev(coupon(usageLimit=5, usedCount=5), [line()])["error"] == "This coupon has reached its usage limit."
    assert ev(coupon(perUserLimit=1), [line()], user_redemptions=1)["error"] == "You have already used this coupon."
    assert "error" not in ev(coupon(perUserLimit=2), [line()], user_redemptions=1)


def test_enforces_the_minimum_order_value():
    assert ev(coupon(minOrder=200000), [line()])["error"] == "Your order does not meet the minimum value for this coupon."


def test_restricts_to_listed_products_or_collections():
    lines = [line(productId="p1"), line(productId="p2", collectionIds=["col2"], lineTotal=50000)]
    assert ev(coupon(productIds=["p2"]), lines)["discount"] == 5000
    assert ev(coupon(collectionIds=["col1"]), lines)["discount"] == 10000
    assert ev(coupon(productIds=["zzz"]), lines)["error"] == "This coupon does not apply to the items in your bag."


def test_ignores_lines_with_issues():
    assert ev(coupon(), [line(issue="Sold out.", lineTotal=0)])["error"]


def test_treats_a_missing_coupon_as_invalid():
    assert ev(None, [line()])["error"]


def test_percent_rounds_half_up():
    assert ev(coupon(value=12.5), [line(lineTotal=101)])["discount"] == 13  # 12.625 → 13
    assert ev(coupon(value=50), [line(lineTotal=101)])["discount"] == 51  # 50.5 → 51 (JS Math.round)


# ---- catalog-rules.test.ts: cart quantity validation ----

def test_accepts_a_valid_quantity():
    assert validate_cart_line(product(), item(2))["ok"] is True


def test_rejects_zero_negative_and_fractional_quantities():
    for q in [0, -1, 1.5, True]:
        assert validate_cart_line(product(), item(q))["ok"] is False


def test_rejects_quantities_above_the_per_line_cap():
    big = product(variants=[variant(stock=500)])
    r = validate_cart_line(big, item(MAX_QTY_PER_LINE + 1))
    assert r["ok"] is False and r["reason"] == f"You can order at most {MAX_QTY_PER_LINE} of an item."


def test_rejects_more_than_is_available_counting_reserved_stock():
    held = product(variants=[variant(stock=5, reserved=4)])
    r = validate_cart_line(held, item(2))
    assert r["ok"] is False and r["available"] == 1 and r["reason"] == "Only 1 left."


def test_rejects_sold_out_missing_variants_and_unpublished_products():
    assert validate_cart_line(product(variants=[variant(stock=0)]), item(1))["reason"] == "Sold out."
    assert validate_cart_line(product(), item(1, "nope"))["reason"] == "Selected option is no longer available."
    assert validate_cart_line(product(status="archived"), item(1))["reason"] == "This product is no longer available."
    assert validate_cart_line(None, item(1))["ok"] is False


def test_demo_products_need_permission():
    demo = product(isDemo=True)
    assert validate_cart_line(demo, item(1))["reason"] == "Demo product — not available for purchase."
    assert validate_cart_line(demo, item(1), allow_demo=True)["ok"] is True
