"""The authoritative bag price. A line-by-line port of zebelladesign-web src/lib/commerce/
(pricing.ts, coupons.ts, catalog-rules.ts, money.ts) so the website and the server always agree.

The pure functions work on website-shaped dicts (camelCase keys, paise, epoch ms) so the website's
own unit tests can be ported unchanged. quote_for() loads those dicts from the database.
"""
import math
import uuid
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

MAX_QTY_PER_LINE = 999  # a sanity bound only: the real limit is the stock on hand
MAX_LINES = 50
DEFAULT_TAX_PERCENT = 5


@dataclass(frozen=True)
class ShippingMethod:
    id: str
    label: str
    fee: int
    free_above: int | None
    eta: str


DEFAULT_METHODS = [ShippingMethod("standard", "Standard Delivery", 9900, 299900, "5–8 business days")]


# ---- money.ts ----

def js_round(x: float) -> int:
    """JavaScript Math.round: halves go up."""
    return int(math.floor(x + 0.5))


def percent_of(amount: int, percent: float) -> int:
    return js_round(amount * percent / 100)


def tax_contained(inclusive: int, rate_percent: float) -> int:
    return 0 if rate_percent <= 0 else js_round(inclusive - inclusive / (1 + rate_percent / 100))


# ---- catalog-rules.ts ----

def effective_price(p: dict) -> int:
    sale = p.get("salePrice")
    return sale if sale is not None and sale > 0 and sale < p["price"] else p["price"]


def available_units(v: dict) -> int:
    return max(0, v["stock"] - v["reserved"])


def validate_cart_line(product: dict | None, item: dict, *, allow_demo: bool = False) -> dict:
    if not product or product.get("status") != "published":
        return {"ok": False, "reason": "This product is no longer available."}
    if product.get("isDemo") and not allow_demo:
        return {"ok": False, "reason": "Demo product — not available for purchase."}
    q = item.get("quantity")
    if not isinstance(q, int) or isinstance(q, bool) or q < 1:
        return {"ok": False, "reason": "Invalid quantity."}
    if q > MAX_QTY_PER_LINE:
        return {"ok": False, "reason": f"You can order at most {MAX_QTY_PER_LINE} of an item."}
    variant = next((v for v in product["variants"] if v["id"] == item.get("variantId")), None)
    if not variant:
        return {"ok": False, "reason": "Selected option is no longer available."}
    available = available_units(variant)
    if available <= 0:
        return {"ok": False, "reason": "Sold out.", "available": 0}
    if q > available:
        return {"ok": False, "reason": f"Only {available} left.", "available": available}
    return {"ok": True, "variant": variant}


# ---- coupons.ts ----

def evaluate_coupon(coupon: dict | None, lines: list[dict], *, now: int, user_redemptions: int = 0) -> dict:
    if not coupon or not coupon.get("active"):
        return {"discount": 0, "error": "This coupon code is not valid."}
    if coupon.get("startsAt") and now < coupon["startsAt"]:
        return {"discount": 0, "error": "This coupon is not active yet."}
    if coupon.get("endsAt") and now > coupon["endsAt"]:
        return {"discount": 0, "error": "This coupon has expired."}
    if coupon.get("usageLimit") is not None and coupon.get("usedCount", 0) >= coupon["usageLimit"]:
        return {"discount": 0, "error": "This coupon has reached its usage limit."}
    if coupon.get("perUserLimit") is not None and user_redemptions >= coupon["perUserLimit"]:
        return {"discount": 0, "error": "You have already used this coupon."}

    products = set(coupon.get("productIds") or []) or None
    collections = set(coupon.get("collectionIds") or []) or None

    def eligible(line):
        if line.get("issue"):
            return False
        if not products and not collections:
            return True
        return bool(products and line["productId"] in products) or any(c in (collections or ()) for c in line["collectionIds"])

    chosen = [l for l in lines if eligible(l)]
    if not chosen:
        return {"discount": 0, "error": "This coupon does not apply to the items in your bag."}
    eligible_total = sum(l["lineTotal"] for l in chosen)
    order_total = sum(l["lineTotal"] for l in lines if not l.get("issue"))
    if coupon.get("minOrder") and order_total < coupon["minOrder"]:
        return {"discount": 0, "error": "Your order does not meet the minimum value for this coupon."}
    discount = percent_of(eligible_total, coupon["value"]) if coupon["type"] == "percent" else int(coupon["value"])
    if coupon.get("maxDiscount") is not None:
        discount = min(discount, coupon["maxDiscount"])
    discount = min(discount, eligible_total)
    return {"discount": max(0, discount)}


# ---- pricing.ts ----

def shipping_fee(method: ShippingMethod | None, after_discount: int) -> int:
    if not method:
        return 0
    if method.free_above is not None and after_discount >= method.free_above:
        return 0
    return method.fee


def build_quote(
    items: list[dict],
    *,
    products: dict[str, dict],
    coupon: dict | None = None,
    coupon_code: str | None = None,
    user_redemptions: int = 0,
    shipping_method: ShippingMethod | None = None,
    tax_percent: float = DEFAULT_TAX_PERCENT,
    now: int | None = None,
    allow_demo: bool = False,
) -> dict:
    now = now if now is not None else int(timezone.now().timestamp() * 1000)
    lines = []
    for item in items:
        product = products.get(item.get("productId"))
        check = validate_cart_line(product, item, allow_demo=allow_demo)
        variant = next((v for v in product["variants"] if v["id"] == item.get("variantId")), None) if product else None
        unit = effective_price(product) if product else 0
        images = (product or {}).get("images") or []
        line = {
            "productId": item.get("productId"),
            "variantId": item.get("variantId"),
            "slug": (product or {}).get("slug", ""),
            "name": product["name"] if product else "Unavailable item",
            "sku": (variant or {}).get("sku") or (product or {}).get("sku", ""),
            "image": images[0]["url"] if images else None,
            "size": (variant or {}).get("size") or None,
            "color": (variant or {}).get("color") or None,
            "quantity": item.get("quantity"),
            "unitPrice": unit,
            "listPrice": (product or {}).get("price", 0),
            "lineTotal": unit * item["quantity"] if check["ok"] else 0,
            "collectionIds": (product or {}).get("collectionIds", []),
            "available": available_units(variant) if variant else 0,
        }
        if not check["ok"]:
            line["issue"] = check["reason"]
        lines.append({k: v for k, v in line.items() if v is not None or k in ("quantity",)})

    subtotal = sum(l["lineTotal"] for l in lines)
    discount = 0
    quote: dict = {}
    if coupon_code:
        res = evaluate_coupon(coupon, lines, now=now, user_redemptions=user_redemptions)
        if res.get("error"):
            quote["couponError"] = res["error"]
        else:
            discount = res["discount"]
            quote["couponCode"] = coupon["code"]
    after_discount = subtotal - discount
    shipping = shipping_fee(shipping_method, after_discount) if lines else 0
    free_above = shipping_method.free_above if shipping_method else None
    quote.update(
        {
            "lines": lines,
            "subtotal": subtotal,
            "discount": discount,
            "shipping": shipping,
            "taxIncluded": tax_contained(after_discount, tax_percent),
            "total": after_discount + shipping,
            "valid": bool(lines) and all(not l.get("issue") for l in lines),
        }
    )
    if free_above is not None and after_discount < free_above and lines:
        quote["freeShippingRemaining"] = free_above - after_discount
    return quote


# ---- request parsing and database loading ----

def parse_items(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise ValidationError({"items": ["Send the bag as a list of items."]})
    if len(raw) > MAX_LINES:
        raise ValidationError({"items": [f"Your bag can hold up to {MAX_LINES} different items."]})
    items = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValidationError({"items": ["Each item needs a product, an option and a quantity."]})
        pid, vid, q = entry.get("productId"), entry.get("variantId"), entry.get("quantity")
        if not (isinstance(pid, str) and 0 < len(pid) <= 64 and isinstance(vid, str) and 0 < len(vid) <= 120):
            raise ValidationError({"items": ["Each item needs a product, an option and a quantity."]})
        if not isinstance(q, int) or isinstance(q, bool) or not -1000 <= q <= 1000:
            raise ValidationError({"items": ["Quantities must be whole numbers."]})
        items.append({"productId": pid, "variantId": vid, "quantity": q})
    # The same option on two lines is one line: otherwise each would be checked against the same stock and limit.
    merged: dict[tuple[str, str], dict] = {}
    for item in items:
        key = (item["productId"], item["variantId"])
        if key in merged:
            merged[key]["quantity"] += item["quantity"]
        else:
            merged[key] = dict(item)
    return list(merged.values())


def _ms(dt: datetime | None) -> int | None:
    return int(dt.timestamp() * 1000) if dt else None


def coupon_dict(c, uses: int) -> dict:
    return {
        "id": str(c.pk), "code": c.code, "type": c.type, "value": c.value, "minOrder": c.min_order, "maxDiscount": c.max_discount,
        "startsAt": _ms(c.starts_at), "endsAt": _ms(c.ends_at), "usageLimit": c.usage_limit, "usedCount": uses,
        "perUserLimit": c.per_user_limit, "productIds": c.product_ids or [], "collectionIds": c.collection_ids or [], "active": c.active,
    }


def product_dict(p) -> dict:
    """Website Product shape with the real stock and reserved counts (not the public, available-only view)."""
    from store.serializers.catalog import PRODUCT_KEYS
    from catalog.serializers import ProductSerializer

    data = ProductSerializer(p).data
    return {key: data.get(key) for key in PRODUCT_KEYS}


def store_settings() -> tuple[list[ShippingMethod], float]:
    from content.models import ContentDocument

    doc = ContentDocument.objects.filter(pk="store_settings").first()
    data = doc.data if doc else {}
    methods = []
    for m in data.get("shippingMethods") or []:
        try:
            methods.append(ShippingMethod(str(m["id"]), str(m.get("label", m["id"])), int(m.get("fee", 0)), int(m["freeAbove"]) if m.get("freeAbove") is not None else None, str(m.get("eta", ""))))
        except (KeyError, TypeError, ValueError):
            continue  # A malformed method in the CMS is skipped rather than breaking checkout.
    rate = data.get("taxInclusiveRatePercent")
    return methods or list(DEFAULT_METHODS), float(rate) if isinstance(rate, (int, float)) and rate >= 0 else DEFAULT_TAX_PERCENT


def choose_method(methods: list[ShippingMethod], method_id) -> ShippingMethod:
    if method_id in (None, ""):
        return methods[0]
    found = next((m for m in methods if m.id == method_id), None)
    if found is None:
        raise ValidationError({"shippingMethodId": ["Please choose a delivery option."]})
    return found


LIVE_PAYMENT_STATES = ("paid", "refund_pending", "refunded")


def live_hold_q(now) -> Q:
    return Q(fulfillment_status="awaiting_payment", hold_expires_at__gt=now)


def coupon_usage(coupon, user) -> tuple[int, int]:
    """(this customer's redemptions, total uses). Unpaid orders still holding stock count, so a coupon
    can't be paid for more times than its limits allow."""
    from orders.models import Order

    now = timezone.now()
    held = Order.objects.filter(live_hold_q(now), coupon_code__iexact=coupon.code)
    mine = 0
    if user is not None and user.is_authenticated:
        mine = Order.objects.filter(Q(payment_status__in=LIVE_PAYMENT_STATES) | live_hold_q(now), user=user, coupon_code__iexact=coupon.code).count()
    return mine, coupon.used_count + held.count()


def quote_for(user, items: list[dict], coupon_code, shipping_method_id, *, lock_coupon: bool = False):
    """Prices a bag from the database. Returns (quote, shipping method, coupon or None)."""
    from catalog.models import Coupon
    from store.views.catalog import published_products

    methods, tax = store_settings()
    method = choose_method(methods, shipping_method_id)
    code = (coupon_code or "").strip().upper() if isinstance(coupon_code, str) else ""
    ids = {i["productId"] for i in items}
    valid_ids = []
    for i in ids:
        try:
            valid_ids.append(uuid.UUID(i))
        except ValueError:
            pass
    products = {str(p.pk): product_dict(p) for p in published_products().filter(pk__in=valid_ids)} if valid_ids else {}
    coupon = None
    coupon_data = None
    redemptions = 0
    if code:
        qs = Coupon.objects.select_for_update() if lock_coupon else Coupon.objects
        coupon = qs.filter(code__iexact=code).first()
        if coupon is not None:
            redemptions, uses = coupon_usage(coupon, user)
            coupon_data = coupon_dict(coupon, uses)
    quote = build_quote(
        items, products=products, coupon=coupon_data, coupon_code=code or None, user_redemptions=redemptions,
        shipping_method=method, tax_percent=tax, allow_demo=settings.ALLOW_DEMO_PURCHASES,
    )
    return quote, method, coupon
