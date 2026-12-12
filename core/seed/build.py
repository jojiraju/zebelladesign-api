"""Sample data for local work. Nothing here is real inventory, customers or sales."""
import json
import random
import uuid
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product, Variant
from content.models import Banner, ContentDocument, NewsletterSubscriber, Testimonial
from orders.models import Order, OrderItem, OrderNote, Refund
from reports.models import ProductEvent

DATA = json.loads((Path(__file__).parent / "catalogue.json").read_text(encoding="utf-8"))
ASSETS = Path(__file__).resolve().parent.parent.parent / "seed_assets"
SIZES = ["S", "M", "L", "XL"]
EVENT_COUNT = 3000
CUSTOMER_COUNT = 260
HISTORY_DAYS = 800
STAFF = [
    ("admin@zebelladesigns.example", "Zebella Admin", "admin", 700),
    ("content@zebelladesigns.example", "Content Editor", "editor", 420),
    ("dispatch@zebelladesigns.example", "Dispatch Team", "fulfillment", 380),
]
ADMIN_EMAIL = STAFF[0][0]


def img(slug: str, n: int) -> str:
    return f"demo/products/{slug}-{n}.{DATA['photos'].get(f'{slug}-{n}', 'svg')}"


def art(name: str) -> str:
    return f"demo/art/{name}"


def clear_demo() -> None:
    demo_products = [str(pk) for pk in Product.objects.filter(is_demo=True).values_list("pk", flat=True)]
    Order.objects.filter(is_demo=True).delete()
    InventoryMovement.objects.filter(product_id__in=demo_products).delete()
    ProductEvent.objects.filter(product_id__in=demo_products).delete()
    Product.objects.filter(is_demo=True).delete()
    Category.objects.filter(pk__in=[c["slug"] for c in DATA["categories"]], products__isnull=True).delete()
    Collection.objects.filter(pk__in=[c["slug"] for c in DATA["collections"]], products__isnull=True).delete()
    Coupon.objects.filter(code__in=["WELCOME10", "FESTIVE500", "ZEBELLA15", "CHRISTMAS20", "MONSOON10", "FREESHIP"]).delete()
    Banner.objects.filter(desktop_image__startswith="demo/").delete()
    Testimonial.objects.filter(quote__in=[t[2] for t in TESTIMONIALS]).delete()
    NewsletterSubscriber.objects.filter(email__endswith="@example.com").delete()
    AuditLog.objects.filter(actor_email__endswith="@zebelladesigns.example").delete()
    User.objects.filter(Q(email__endswith="@zebelladesigns.example") | Q(email__endswith="@seed.example.com")).delete()


def copy_assets() -> None:
    for path in ASSETS.rglob("*"):
        if path.is_file():
            name = path.relative_to(ASSETS).as_posix()
            if not default_storage.exists(name):
                default_storage.save(name, ContentFile(path.read_bytes()))


TESTIMONIALS = [
    ("Ananya S.", "Bengaluru", "The anarkali fits beautifully and the colour is exactly like the photos. Got so many compliments at the wedding.", True, "published"),
    ("Meera K.", "Hyderabad", "Lovely quality for the price. The cotton salwar set is my new everyday favourite.", True, "published"),
    ("Priya R.", "Chennai", "Ordered the Christmas frock for my daughter — the velvet is soft and the bow is adorable.", True, "published"),
    ("Sana A.", "Mumbai", "Fast delivery and beautiful packaging. The co-ord set is so comfortable.", True, "published"),
    ("Divya M.", "Kochi", "The gown looked stunning at my cousin's reception. Fits true to size.", True, "published"),
    ("Ishita P.", "Pune", "Great customer service — they helped me pick the right size.", False, "draft"),
]


class Builder:
    def __init__(self, password: str):
        self.r = random.Random(20261105)
        self.now = timezone.now()
        self.password = password

    def ago(self, days: float = 0, hours: float = 0) -> datetime:
        return self.now - timedelta(days=days, hours=hours)

    def pick(self, seq):
        return seq[int(self.r.random() * len(seq))]

    def run(self) -> None:
        self.taxonomy()
        self.products()
        self.coupons()
        self.users()
        self.orders()
        self.movements()
        self.events()
        self.content()
        self.newsletter()
        self.audit()

    def taxonomy(self) -> None:
        specs = DATA["products"]
        for i, c in enumerate(DATA["categories"]):
            first = next(p for p in specs if p["cat"] == c["slug"])
            Category.objects.update_or_create(slug=c["slug"], defaults={
                "name": c["name"], "description": c["description"], "image_url": img(first["slug"], 1), "order": i,
                "seo_title": f"{c['name']} | Zebella Designs", "seo_description": c["description"],
            })
        for i, c in enumerate(DATA["collections"]):
            ext = DATA["photos"].get(f"collection-{c['slug']}")
            Collection.objects.update_or_create(slug=c["slug"], defaults={
                "name": c["name"], "description": c["description"], "order": i, "featured": bool(c.get("featured")),
                "image_url": art(f"collection-{c['slug']}.{ext}") if ext else art("collection-1.svg"),
                "seo_title": f"{c['name']} | Zebella Designs",
            })

    def products(self) -> None:
        self.product_rows, self.variant_rows = [], {}
        collections = {}
        for i, s in enumerate(DATA["products"]):
            status = "archived" if i == 7 else "draft" if i % 11 == 10 else "published"
            product = Product(
                id=uuid.uuid4(), name=s["name"], slug=s["slug"], sku=s["code"], is_demo=True, status=status,
                description=(
                    f"<p>{s['desc']}</p><h3>Fabric</h3><ul><li>{s['fabric']}</li><li>Lined for comfort</li></ul>"
                    "<h3>Sizes available</h3><ul><li>S: 34″ bust</li><li>M: 36″</li><li>L: 38″</li><li>XL: 40″</li></ul>"
                ),
                fabric=s["fabric"], care="Dry clean recommended. Steam iron on low heat. Store on a padded hanger.",
                size_guide="<p>Bust: S 34″ · M 36″ · L 38″ · XL 40″. Need a custom fit? Message us.</p>",
                category_id=s["cat"], price=s["mrp"] * 100, sale_price=s["sale"] * 100 if s.get("sale") else None,
                images=[{"path": img(s["slug"], n), "alt": f"{s['name']} — view {n}"} for n in (1, 2)],
                low_stock_threshold=3, featured="f" in s["flags"], new_arrival="n" in s["flags"], best_seller="b" in s["flags"],
                sold_count=s["sold"], seo={"title": f"{s['name']} | Zebella Designs", "description": s["desc"]},
                created_at=self.ago(20 + i * 9),
            )
            self.product_rows.append((product, s))
            collections[product.pk] = s["cols"]
        Product.objects.bulk_create([p for p, _ in self.product_rows])
        for product, s in self.product_rows:
            product.collections.set(collections[product.pk])
        variants = []
        for i, (product, s) in enumerate(self.product_rows):
            position = 0
            rows = []
            for ci, ck in enumerate(s["colors"]):
                color = DATA["colors"][ck]
                for si, size in enumerate(SIZES):
                    seed = (i * 7 + ci * 5 + si * 3) % 11
                    stock = 0 if s["slug"] == "polka-frock-navy" or seed == 0 else 2 if seed == 1 else 3 if seed == 2 else 4 + seed * 2
                    rows.append(Variant(
                        product=product, key=f"{ck}-{size.lower()}", sku=f"{s['code']}-{ck.upper()}-{size}", size=size,
                        color=color["name"], color_hex=color["hex"], stock=stock, reserved=1 if seed == 5 else 0, position=position,
                    ))
                    position += 1
            self.variant_rows[product.pk] = rows
            variants += rows
        Variant.objects.bulk_create(variants)

    def coupons(self) -> None:
        rows = [
            ("WELCOME10", "percent", 10, 99900, None, -400, None, None, 1, True, []),
            ("FESTIVE500", "fixed", 50000, 299900, None, -60, 30, 500, 2, True, []),
            ("ZEBELLA15", "percent", 15, 199900, 100000, -200, None, 1000, 1, True, []),
            ("CHRISTMAS20", "percent", 20, 149900, 150000, -10, 50, 300, 1, True, ["christmas-collection"]),
            ("MONSOON10", "percent", 10, 99900, None, -300, -220, 200, None, False, []),
            ("FREESHIP", "fixed", 9900, 0, None, -120, None, None, None, False, []),
        ]
        self.coupon_rows = [
            Coupon(
                code=code, type=kind, value=value, min_order=min_order, max_discount=max_discount,
                starts_at=self.now + timedelta(days=start), ends_at=self.now + timedelta(days=end) if end is not None else None,
                usage_limit=limit, per_user_limit=per_user, active=active, collection_ids=cols,
            )
            for code, kind, value, min_order, max_discount, start, end, limit, per_user, active, cols in rows
        ]
        Coupon.objects.bulk_create(self.coupon_rows)

    def users(self) -> None:
        r, unusable = self.r, make_password(None)
        self.staff = [
            User.objects.create_user(email=email, password=self.password, name=name, role=role, verified=True, date_joined=self.ago(age), last_login=self.ago(hours=hour))
            for (email, name, role, age), hour in zip(STAFF, (1, 48, 6))
        ]
        customers = []
        for i in range(CUSTOMER_COUNT):
            created = self.ago(int(r.random() ** 0.8 * 760), hours=r.random() * 24)
            first, last = self.pick(DATA["FIRST"]), self.pick(DATA["LAST"])
            if r.random() < 0.38:
                signed_in = created + timedelta(days=int(r.random() * 120))
            else:
                signed_in = self.ago(int(r.random() ** 2 * 90))
            customers.append(User(
                email=f"{first.lower()}.{last.lower()}{i}@seed.example.com", name=f"{first} {last}", password=unusable,
                verified=r.random() < 0.92, date_joined=created, last_login=min(self.now, max(created, signed_in)),
            ))
        User.objects.bulk_create(customers)
        self.customers = customers

    def _pick_weighted(self, seq, weights):
        x, i = self.r.random() * sum(weights), 0
        while i < len(seq) - 1 and x > weights[i]:
            x -= weights[i]
            i += 1
        return seq[i]

    def _line(self, weights):
        r = self.r
        product, spec = self._pick_weighted(self.product_rows, weights)
        variant = self.pick(self.variant_rows[product.pk])
        qty = 2 if r.random() < 0.14 else 1
        unit = product.sale_price or product.price
        return product, OrderItem(
            product=product, product_ref=str(product.pk), variant_key=variant.key, name=product.name, sku=variant.sku,
            image=product.images[0]["path"], size=variant.size, color=variant.color, quantity=qty, unit_price=unit, line_total=unit * qty,
        )

    def orders(self) -> None:
        r, now = self.r, self.now
        weights = [s["sold"] + 20 for _, s in self.product_rows]
        active = [c for c in self.coupon_rows if c.active]
        shoppers = self.customers
        orders, items, notes, refunds = [], [], [], []
        used = {c.code: 0 for c in self.coupon_rows}
        sold: dict[tuple, int] = {}
        start = (now - timedelta(days=HISTORY_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
        n = 0
        for offset in range(HISTORY_DAYS + 1):
            day = start + timedelta(days=offset)
            days_ago = (now - day).total_seconds() / 86400
            festive = 1.5 if day.month in (10, 11, 12) else 1.2 if day.month == 4 else 1
            weekend = 1.25 if day.weekday() >= 5 else 1
            count = int((0.7 + (1 - days_ago / HISTORY_DAYS) * 1.6) * festive * weekend + r.random() * 1.8)
            for _ in range(count):
                created = day + timedelta(days=r.random() * 0.9)
                if created > now:
                    continue
                n += 1
                user = shoppers[int(r.random() ** 1.6 * len(shoppers))]
                lines = [self._line(weights) for _ in range(1 + (r.random() < 0.38) + (r.random() < 0.1))]
                subtotal = sum(i.line_total for _, i in lines)
                coupon = self.pick(active) if r.random() < 0.2 else None
                discount = 0
                if coupon and subtotal >= (coupon.min_order or 0):
                    if coupon.type == "percent":
                        discount = min(round(subtotal * coupon.value / 100), coupon.max_discount or 10**12)
                    else:
                        discount = int(coupon.value)
                    used[coupon.code] += 1
                discount = min(discount, subtotal)
                shipping = 0 if subtotal - discount >= 299900 else 9900
                total = subtotal - discount + shipping
                payment, fulfilment = self._statuses((now - created).total_seconds() / 86400)
                paid = payment in ("paid", "refunded")
                state, city, pincode = self._pick_weighted(DATA["PLACES"], DATA["PLACE_W"])
                phone = f"9{int(100000000 + r.random() * 899999999)}"
                order = Order(
                    id=f"ZB-{24000 + n}", user=user, email=user.email, phone=phone, is_demo=True,
                    shipping_address={
                        "fullName": user.name, "phone": phone, "line1": f"{int(1 + r.random() * 240)}, {self.pick(['Rose Villa', 'Lake View Apartments', 'MG Road', 'Temple Street', 'Green Park', 'Palm Residency'])}",
                        "city": city, "state": state, "pincode": pincode,
                    },
                    subtotal=subtotal, discount=discount, coupon_code=coupon.code if discount else "", shipping=shipping,
                    tax_included=round(total * 5 / 105), total=total, payment_mode="test", payment_status=payment, fulfillment_status=fulfilment,
                    provider_order_id=f"order_{uuid.UUID(int=r.getrandbits(128)).hex[:14]}",
                    provider_payment_id=f"pay_{uuid.UUID(int=r.getrandbits(128)).hex[:14]}" if paid or payment == "failed" else "",
                    paid_at=created + timedelta(seconds=45) if paid else None, created_at=created,
                )
                if fulfilment in ("shipped", "delivered"):
                    order.tracking = self._tracking(created)
                if fulfilment == "cancelled":
                    order.cancel_reason = self.pick(["Customer requested cancellation", "Size unavailable", "Address could not be verified", "Duplicate order", "Payment issue"])
                if payment == "refunded":
                    refunds.append(Refund(order=order, provider_refund_id=f"rfnd_{uuid.UUID(int=r.getrandbits(128)).hex[:14]}", amount=total, status="processed", reason=order.cancel_reason, actor=ADMIN_EMAIL, at=created + timedelta(days=2)))
                if r.random() < 0.08:
                    notes.append(OrderNote(order=order, text=self.pick(["Customer asked for gift wrap.", "Called to confirm address.", "Priority dispatch requested.", "Fabric swatch sent before stitching."]), by=ADMIN_EMAIL, at=created + timedelta(hours=1)))
                orders.append(order)
                for product, item in lines:
                    item.order = order
                    items.append(item)
                    if paid and fulfilment != "cancelled":
                        key = (product.pk, item.variant_key)
                        sold[key] = sold.get(key, 0) + item.quantity
        self._keep_recent_orders_live(orders)
        Order.objects.bulk_create(orders, batch_size=500)
        OrderItem.objects.bulk_create(items, batch_size=500)
        OrderNote.objects.bulk_create(notes, batch_size=500)
        Refund.objects.bulk_create(refunds, batch_size=500)
        for coupon in self.coupon_rows:
            coupon.used_count = used[coupon.code]
        Coupon.objects.bulk_update(self.coupon_rows, ["used_count"])
        self.order_rows, self.sold = orders, sold
        self.order_items = items

    def _statuses(self, age: float) -> tuple[str, str]:
        r, x = self.r, self.r.random()
        if x < 0.06:
            return "failed", "awaiting_payment"
        if x < 0.1:
            return ("failed" if age > 3 else "pending"), "awaiting_payment"
        if x < 0.165:
            return ("refunded" if r.random() < 0.55 else "refund_pending"), "cancelled"
        if age < 1.2:
            return "paid", "processing"
        if age < 2.5:
            return "paid", self.pick(["processing", "packed"])
        if age < 6:
            return "paid", self.pick(["packed", "shipped", "shipped"])
        if age < 9 and r.random() < 0.35:
            return "paid", "shipped"
        return "paid", "delivered"

    def _tracking(self, created: datetime) -> dict:
        carrier, url = self.pick(DATA["CARRIERS"])
        shipped = created + timedelta(hours=5 + int(self.r.random() * 54))
        return {
            "carrier": carrier, "trackingNumber": f"{carrier[:2].upper()}{int(1e9 + self.r.random() * 8e9)}", "url": url,
            "shippedAt": round(shipped.timestamp() * 1000),
        }

    def _keep_recent_orders_live(self, orders: list) -> None:
        """Makes sure every active status shows near the top of the order list."""
        for i, status in enumerate(["awaiting_payment", "processing", "processing", "packed", "packed", "shipped"]):
            order = orders[-14 + i]
            order.fulfillment_status, order.cancel_reason = status, ""
            order.payment_status = "pending" if i == 0 else "paid"
            order.paid_at = None if i == 0 else order.created_at + timedelta(seconds=45)
            order.provider_payment_id = "" if i == 0 else order.provider_payment_id or "pay_seeded"
            order.tracking = self._tracking(order.created_at) if i == 5 else None

    def movements(self) -> None:
        r, rows = self.r, []
        for product, _ in self.product_rows:
            for v in self.variant_rows[product.pk]:
                sold = self.sold.get((product.pk, v.key), 0)
                rows.append(InventoryMovement(product_id=str(product.pk), variant_key=v.key, delta=v.stock + v.reserved + sold, reason="initial stock", actor=ADMIN_EMAIL, created_at=product.created_at))
                if r.random() < 0.12:
                    rows.append(InventoryMovement(product_id=str(product.pk), variant_key=v.key, delta=-1, reason=self.pick(["damaged in handling", "stock recount"]), actor=STAFF[2][0], created_at=self.ago(int(r.random() * 120))))
                if r.random() < 0.1:
                    rows.append(InventoryMovement(product_id=str(product.pk), variant_key=v.key, delta=6, reason="restock from workshop", actor=ADMIN_EMAIL, created_at=self.ago(int(r.random() * 200))))
        cutoff = self.ago(200)
        for item in self.order_items:
            order = item.order
            if order.payment_status == "paid" and order.fulfillment_status != "cancelled" and order.created_at > cutoff:
                rows.append(InventoryMovement(product_id=item.product_ref, variant_key=item.variant_key, delta=-item.quantity, reason="order", order_id=order.pk, created_at=order.created_at))
        InventoryMovement.objects.bulk_create(rows, batch_size=500)

    def events(self) -> None:
        r, weights, rows = self.r, [s["sold"] + 20 for _, s in self.product_rows], []
        for _ in range(EVENT_COUNT):
            product, _spec = self._pick_weighted(self.product_rows, weights)
            kind = "view" if r.random() < 0.72 else "cart" if r.random() < 0.6 else "wishlist"
            rows.append(ProductEvent(product_id=str(product.pk), name=product.name, type=kind, created_at=self.ago(int(r.random() ** 1.7 * 420))))
        ProductEvent.objects.bulk_create(rows, batch_size=500)

    def content(self) -> None:
        for i, (heading, desc, cta, href, desktop, mobile, status, start, end) in enumerate([
            ("Designed to be remembered", "The signature edit — embroidered anarkalis and gowns.", "Shop the collection", "/shop", "hero-banner.webp", "hero-banner-mobile.webp", "published", -60, None),
            ("New Arrivals", "Fresh silhouettes, just landed.", "Shop now", "/shop?sort=newest", "hero-new-arrivals.webp", "hero-new-arrivals-mobile.webp", "published", -20, 40),
            ("Festive Collection", "Embroidered, trimmed and made for celebrations.", "Explore collection", "/collections/festive-wear", "hero-festive.webp", "hero-festive-mobile.webp", "published", -5, 60),
            ("Elegant Ethnic Wear", "Draft — scheduled for the wedding season.", "Shop the collection", "/shop", "hero-ethnic.webp", "hero-ethnic-mobile.webp", "draft", 30, 90),
        ]):
            Banner.objects.create(
                heading=heading, description=desc, cta_label=cta, href=href, desktop_image=art(desktop), mobile_image=art(mobile), status=status, order=i,
                starts_at=self.now + timedelta(days=start), ends_at=self.now + timedelta(days=end) if end is not None else None,
            )
        for name, location, quote, verified, status in TESTIMONIALS:
            Testimonial.objects.create(name=name, location=location, quote=quote, verified=verified, status=status)

        pids = [(str(p.pk), p) for p, _ in self.product_rows]
        ContentDocument.objects.update_or_create(pk="homepage", defaults={"data": {
            "hero": {"textInImage": True, "imageUrl": art("hero-banner.webp"), "mobileImageUrl": art("hero-banner-mobile.webp"), "heading": "Designed to be remembered", "ctaHref": "/shop"},
            "featuredCollections": [
                {"title": "New Arrivals", "subtitle": "Just landed", "imageUrl": art("tile-new.webp"), "href": "/shop?sort=newest", "size": "large"},
                {"title": "Christmas Collection", "imageUrl": art("collection-christmas-collection.webp"), "href": "/collections/christmas-collection", "size": "tall"},
                {"title": "Festive Wear", "imageUrl": art("collection-festive-wear.webp"), "href": "/collections/festive-wear", "size": "wide"},
                {"title": "Signature Collection", "imageUrl": art("collection-signature-collection.webp"), "href": "/collections/signature-collection", "size": "small"},
                {"title": "Best Sellers", "imageUrl": art("tile-best.webp"), "href": "/shop?sort=popular", "size": "small"},
            ],
            "featuredProductIds": [pid for pid, p in pids if p.featured or p.best_seller][:8],
            "brandStory": {
                "eyebrow": "Our Story", "heading": "Small, soft, ours.",
                "body": "<p>Zebella began as a quiet dream: clothes made with the same care a nurse gives her patients. Every piece is designed in-house, finished by hand and made to be remembered.</p>",
                "imageUrl": img("embroidered-gown-royal-blue", 1),
                "points": [{"title": "A nurse's heart", "text": "Made with the same care a nurse gives."}, {"title": "Our own label", "text": "Our own name stitched inside."}, {"title": "Starting small", "text": "Small in India, dreaming worldwide."}],
            },
            "social": [{"imageUrl": p.images[0]["path"], "href": f"/products/{p.slug}", "alt": f"{p.name}, styled"} for _, p in pids[:6]],
            "editorialMessage": "Designed to be remembered.",
        }})
        ContentDocument.objects.update_or_create(pk="store_settings", defaults={"data": {
            "announcements": [{"id": "a1", "text": "Free shipping on orders above ₹2,999", "href": "/shop"}, {"id": "a2", "text": "The Christmas Collection is here", "href": "/collections/christmas-collection"}, {"id": "a3", "text": "Handcrafted just for you", "href": "/about"}],
            "shippingMethods": [{"id": "standard", "label": "Standard Delivery", "fee": 9900, "freeAbove": 299900, "eta": "5–8 business days"}, {"id": "express", "label": "Express Delivery", "fee": 24900, "freeAbove": None, "eta": "2–3 business days"}],
            "taxInclusiveRatePercent": 5,
            "contact": {"email": "hello@zebelladesigns.example", "phone": "+91 90000 00000", "address": "Zebella Designs Studio\n12, Fashion Street, Kochi, Kerala, India", "hours": "Mon–Sat, 10:30 am – 7:00 pm"},
            "social": {"instagram": "https://www.instagram.com/", "facebook": "https://www.facebook.com/", "pinterest": "https://www.pinterest.com/", "youtube": "https://www.youtube.com/"},
            "footer": {"description": "Contemporary ethnic and festive wear, designed with care and made to be remembered."},
            "newsletter": {"enabled": True, "heading": "Join the Zebella list", "consent": "By subscribing you agree to receive occasional emails about new collections. Unsubscribe anytime."},
            "policies": json.loads((Path(__file__).resolve().parents[2] / "content" / "default_policies.json").read_text(encoding="utf-8")),
            "faq": [
                {"q": "How do I find my size?", "a": "<p>Use the size guide on each product page. For a custom fit, message us with your measurements.</p>"},
                {"q": "How long does delivery take?", "a": "<p>Standard delivery takes 5–8 business days across India.</p>"},
                {"q": "Can I return or exchange an item?", "a": "<p>Damage, defects or missing items must be reported within 24 hours of delivery, with an unboxing video.</p>"},
                {"q": "How do I track my order?", "a": "<p>Use the Track Order page with your order ID and email, or check My Account.</p>"},
            ],
            "pincodeCheck": {"enabled": True, "note": "Delivery is available at your PIN code. Estimated 5–8 business days."},
        }})

    def newsletter(self) -> None:
        r = self.r
        NewsletterSubscriber.objects.bulk_create([
            NewsletterSubscriber(
                email=f"{self.pick(DATA['FIRST']).lower()}.{self.pick(DATA['LAST']).lower()}{i}@example.com",
                source=self.pick(["footer", "footer", "popup", "checkout"]), created_at=self.ago(int(r.random() ** 1.4 * 300)),
            )
            for i in range(84)
        ])

    def audit(self) -> None:
        r = self.r
        products = [p for p, _ in self.product_rows]
        def p():
            return str(self.pick(products).pk)
        def o():
            return self.pick(self.order_rows).pk
        actions = [
            ("product.update", p, {"field": "price"}), ("product.create", p, {"name": products[0].name}),
            ("order.status", o, {"to": "shipped"}), ("order.tracking", o, {"carrier": "Delhivery"}),
            ("inventory.adjust", p, {"delta": 4}), ("coupons.update", lambda: str(self.pick(self.coupon_rows).pk), None),
            ("settings.store.update", lambda: "settings/store", None), ("homepageContent.main.update", lambda: "homepageContent/main", None),
        ]
        rows = []
        for _ in range(46):
            action, target, detail = self.pick(actions)
            who = self.pick(self.staff)
            rows.append(AuditLog(actor=str(who.pk), actor_email=who.email, action=action, target=target(), detail=detail, created_at=self.ago(int(r.random() ** 1.5 * 60))))
        AuditLog.objects.bulk_create(rows)


def build(password: str) -> None:
    Builder(password).run()
