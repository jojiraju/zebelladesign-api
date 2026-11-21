# Storefront and Commerce Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve every endpoint the Next.js storefront (`zebelladesign-web`) calls, under `/api/store/`, so shoppers can browse, sign up, keep a cart, use coupons, pay with Razorpay and follow orders.

**Architecture:** A new Django app `store` holds storefront views, serializers, customer auth, the quote engine and checkout services. It reads and writes the existing `accounts`, `catalog`, `content` and `orders` models (with a few new fields). All Razorpay access goes through `orders.gateway.get_gateway()`.

**Tech Stack:** Django 5.2, DRF, PostgreSQL 17, razorpay SDK, pytest + pytest-django.

**Spec:** `docs/superpowers/specs/2026-11-21-storefront-commerce-design.md` (read it; it is the authority). Website contract files: `../zebelladesign-web/src/lib/types.ts`, `src/lib/content.ts`, `src/lib/api/auth.ts`, `src/lib/mock/api.ts`, `src/lib/commerce/*.ts`, `src/components/**` call sites.

## Global Constraints

- PostgreSQL only; tests run on it (`pytest` from `zebelladesign-api`, settings `config.test_settings`).
- Money is integer paise. Timestamps sent to the website are epoch ms.
- Every storefront route is under `/api/store/`; admin routes and their 571 tests stay unchanged and green.
- Storefront errors: `{"error": str, "code": str}` plus `"fields": {camelName: message}` for validation; admin keeps `{message, errors}`.
- Storefront list endpoints return plain JSON arrays (no `{count, results}`), except where the website wraps: `{products}`, `{orders}`, `{quote, configured}`.
- Customer-facing messages fixed by the website's `src/lib/commerce/*.ts` are copied verbatim.
- Store tokens never authenticate admin endpoints; admin JWTs never authenticate store endpoints; any user with a role is refused by store auth on every request.
- `FakeGateway` stays refused when DEBUG is off; `ALLOW_DEMO_PURCHASES=true` is refused when DEBUG is off.
- Commits are local only. End each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Price changed in the CMS between the shopper's quote and their Pay click → checkout charges the new server total, never the old one (Task 9 test `test_checkout_uses_current_price_not_earlier_quote`).
2. Browser verify and Razorpay webhook both arrive, in either order, possibly concurrently → stock taken once, coupon counted once (Task 10 `test_verify_then_webhook_is_one_payment`, `test_webhook_then_verify_is_one_payment`).
3. A customer requests another customer's order id on `/orders/:id`, `/checkout/retry` or `/checkout/verify` → 404, nothing changes (Task 7 / Task 10 tests named `..._other_customer_404`).
4. Username or email typed with different case or spaces at register/login (`Priya` vs `priya `, `A@X.com` vs `a@x.com`) → treated as the same account; register refuses the duplicate (Task 2 `test_username_and_email_are_case_insensitive`).
5. Malformed bodies on public endpoints (non-object JSON, `items` not a list, quantity as string, 500 lines) → 400 `{error}` not 500 (Task 5 `test_quote_rejects_malformed_items`, Task 6 `test_cart_rejects_malformed_items`).

---

### Task 1: Store app, routing, error format, settings

**Files:**
- Create: `store/__init__.py`, `store/apps.py`, `store/urls.py`, `store/views/__init__.py`
- Modify: `config/settings.py` (INSTALLED_APPS, CORS default + `http://localhost:3000`, new settings), `config/urls.py` (`path("api/store/", include("store.urls"))`), `config/checks.py`, `core/exceptions.py`, `.env.example`
- Test: `tests/test_store_basics.py`

**Interfaces:**
- Produces: `store.views.base.StoreView(APIView)` with `authentication_classes = []`, `permission_classes = [AllowAny]`; `core.exceptions.is_store_request(request) -> bool` (path starts with `/api/store/`); settings `SITE_URL`, `RAZORPAY_WEBHOOK_SECRET`, `ALLOW_DEMO_PURCHASES`, `PAYMENT_HOLD_MINUTES=30`, `DEFAULT_FROM_EMAIL`, `STORE_CONTACT_EMAIL`, `EMAIL_BACKEND` (console when DEBUG unless set); throttle rates `store_login 5/min`, `store_register 5/hour`, `store_reset 5/hour`, `store_track 10/min`, `store_contact 5/hour`, `store_newsletter 10/hour`.
- `validate_runtime(..., allow_demo_purchases: bool)` raises when DEBUG off and it is true.

- [ ] **Step 1: Write failing tests**

```python
def test_unknown_store_path_uses_store_error_shape(anon):
    r = anon.get("/api/store/nope")
    assert r.status_code == 404 and set(r.json()) >= {"error", "code"}

def test_store_validation_error_shape(rf):
    request = rf.post("/api/store/x")
    r = api_exception_handler(ValidationError({"email": ["Bad."]}), {"request": request})
    assert r.data == {"error": "Email: Bad.", "code": "invalid", "fields": {"email": "Bad."}}

def test_admin_errors_unchanged(anon):
    r = anon.get("/api/admin/products")
    assert r.status_code == 401 and "message" in r.json() and "error" not in r.json()

def test_cors_allows_website_dev_origin(settings):
    assert "http://localhost:3000" in settings.CORS_ALLOWED_ORIGINS

def test_demo_purchases_refused_without_debug():
    with pytest.raises(ImproperlyConfigured):
        validate_runtime(debug=False, secret_key="x" * 40, payments_backend="razorpay", allow_demo_purchases=True)
```
- [ ] **Step 2: Run, expect FAIL** — `pytest tests/test_store_basics.py -v` → failures (no route, no app).
- [ ] **Step 3: Implement.** In `api_exception_handler`, after building the admin body, if `is_store_request(context["request"])` convert: `error` = the message, `code` = `exc.default_code`/`get_codes()` first code (`"not_found"`, `"not_authenticated"`, `"invalid"`, `"throttled"`, `"server_error"` for 500), `fields` = first message per field (camelCase) for validation errors. Unmatched `/api/store/*` paths: add a catch-all `re_path(r"^.*$", StoreNotFound.as_view())` as the last pattern in `store/urls.py` that raises `NotFound("Not found.")`.
- [ ] **Step 4: Run, expect PASS**; then full suite `pytest -q` → all green.
- [ ] **Step 5: Commit** `feat(store): store app, routing and storefront error format`.

### Task 2: Customer accounts and store sessions

**Files:**
- Create: `store/models.py` (`CustomerSession`, `CustomerProfile`, `Cart`), `store/auth.py`, `store/serializers/accounts.py`, `store/views/auth.py`, migrations (`accounts` for `username`, `store` initial)
- Modify: `accounts/models.py` (add `username`), `accounts/services.py` (`set_role` deletes store sessions), `store/urls.py`
- Test: `tests/test_store_auth.py`

**Interfaces:**
- `User.username`: `CharField(max_length=30, null=True, blank=True)`; unique constraint on `Lower("username")`; stored lower-cased.
- `CustomerSession(id uuid, user FK, token_hash CharField(64, unique), created_at, expires_at, last_used_at)`.
- `CustomerProfile(user OneToOne pk, display_name, phone, addresses JSON list, wishlist JSON list)`.
- `Cart(user OneToOne pk, items JSON list, coupon_code, updated_at)` (used in Task 6).
- `store.auth.issue_session(user) -> str` (raw token, `secrets.token_urlsafe(32)`, stores sha256 hex, 30-day expiry); `store.auth.end_sessions(user) -> None`; `store.auth.StoreTokenAuthentication` (Bearer; unknown/expired → `AuthenticationFailed("Please sign in again.")`; user inactive or `role` not null → same failure; updates `last_used_at` at most once per minute); `store.views.base.CustomerView(StoreView)` with that authenticator and `IsAuthenticated`.
- `store.serializers.accounts.session_payload(user, token=None) -> dict` → `{token?, user: {id, username, email, phone, displayName}, profile: {displayName, email, phone, addresses, wishlist}}`.
- Routes: `auth/register`, `auth/login`, `auth/me`, `auth/logout`, `auth/resend-verification`, `me/profile` (PATCH).

- [ ] **Step 1: Write failing tests** (names and core assertions):

```python
def test_register_returns_session(anon):
    r = anon.post("/api/store/auth/register", {"name": "Priya S", "username": "Priya_s", "email": "P@X.com", "password": "rose-garden-2026"})
    assert r.status_code == 201
    b = r.json(); assert b["token"] and b["user"]["username"] == "priya_s" and b["user"]["email"] == "p@x.com"
    assert b["profile"]["displayName"] == "Priya S"

def test_username_and_email_are_case_insensitive(anon): # register Priya/A@X.com, then "priya " / "a@x.com" duplicates → 400 with fields.username / fields.email; login with " PRIYA " and with "A@x.com" both 200
def test_register_rules(anon):        # username "ab", "bad name!", 31 chars → 400 fields.username; weak password "12345678" → 400 fields.password
def test_login_wrong_password(anon):  # 401 {"error": "Incorrect username or password.", "code": ...}
def test_staff_cannot_sign_in_to_store(anon, make_user):  # staff with username → 403 error "Use a customer account to shop."
def test_me_and_logout(anon):          # Bearer token → /auth/me 200 {user, profile}; logout → 200; me again → 401
def test_expired_session_rejected(anon)  # set expires_at in the past → 401
def test_admin_jwt_not_accepted_on_store(api_as) # staff JWT via simplejwt on /api/store/auth/me → 401
def test_store_token_not_accepted_on_admin(anon) # customer store token on /api/admin/products → 401
def test_promoted_customer_loses_store_sessions(...)  # set_role(admin, customer, "editor") → old token 401; also role set directly in DB → 401 on next request
def test_profile_patch_merges_known_keys(anon)  # PATCH {displayName, phone, addresses:[...], wishlist:[...], role:"admin"} → 200, role ignored, values saved
def test_profile_limits(anon)  # 11 addresses → 400; address missing pincode → 400; 201 wishlist ids → 400
def test_login_throttled(anon)  # 6th attempt within a minute → 429 {"error", "code": "throttled"}
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Address validation mirrors the website's `addressSchema` (read `../zebelladesign-web/src/lib/validation.ts`): same required fields and limits; each saved address gets `id` (uuid hex) if missing. Login identifier: contains `@` → email lookup, else username lookup, both lower-cased and stripped; then `check_password`. Register runs `validate_password` with the new user instance. Staff refusal happens after a correct password only (don't reveal staff accounts on wrong passwords).
- [ ] **Step 4: Run, expect PASS; full suite green.**
- [ ] **Step 5: Commit** `feat(store): customer accounts, store sessions and profile`.

### Task 3: Password reset

**Files:** Modify `store/views/auth.py`, `store/urls.py`; Create `store/emails.py`; Test `tests/test_store_password_reset.py`

**Interfaces:**
- `store.emails.send(to: str, subject: str, body: str) -> None` (uses `send_mail` with `DEFAULT_FROM_EMAIL`, `fail_silently=False`, logs and swallows `SMTPException`).
- Reset token format: `<urlsafe_base64(user.pk)>.<default_token_generator.make_token(user)>`. Link: `f"{SITE_URL}/reset-password?token={token}"`. `PASSWORD_RESET_TIMEOUT = 86400`.
- Routes `auth/password-reset {identifier}` → always `{ok: true}`; `auth/password-reset/confirm {token, password}` → `{ok: true}` or 400 `"This reset link is invalid or has expired."`.

- [ ] **Step 1: Failing tests:** `test_reset_sends_link_for_customer` (mailoutbox has 1 mail to the customer containing `/reset-password?token=`); `test_reset_unknown_or_staff_identifier_still_ok_and_sends_nothing`; `test_confirm_sets_password_and_ends_sessions` (old token 401, login with new password 200); `test_confirm_rejects_reused_or_garbage_token`; `test_confirm_runs_password_validators`.
- [ ] **Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS; suite green.**
- [ ] **Step 5: Commit** `feat(store): password reset by email`.

### Task 4: Public catalogue and content

**Files:** Create `store/serializers/catalog.py`, `store/views/catalog.py`; Modify `store/urls.py`; Test `tests/test_store_catalog.py`

**Interfaces:**
- `store.serializers.catalog.public_product(p: Product) -> dict`: website `Product` shape (`types.ts`), built from `catalog.serializers.ProductSerializer` output; each variant `stock = max(0, stock - reserved)`, `reserved = 0`; `categorySlug = categoryId`; `createdAt`/`updatedAt` epoch ms.
- `store.views.catalog.published_products() -> QuerySet` (status published, prefetch variants and collections) — reused by Task 5.
- Routes: `catalog/products`, `catalog/categories`, `catalog/collections`, `products/by-ids`, `content/settings`, `content/homepage`, `content/banners`, `content/testimonials`.

- [ ] **Step 1: Failing tests:**

```python
def test_products_lists_published_only_as_plain_array(anon): # draft + archived + published → 1 item; body is a list
def test_product_shape_matches_website_type(anon):  # keys == website Product keys used by the site: id, slug, name, sku, description, fabric, care, categoryId, categorySlug, collectionIds, images, videoUrl, price, salePrice, variants, lowStockThreshold, status, featured, newArrival, bestSeller, soldCount, sizeGuide, seo, isDemo, createdAt, updatedAt
def test_variant_stock_is_available_units(anon):     # stock 5 reserved 2 → stock 3, reserved 0, id == variant key
def test_by_ids(anon)                               # → {"products": [...]} published only; 101 ids → 400
def test_categories_and_collections_visible_ordered(anon)
def test_content_documents_return_urls_or_empty(anon) # stored path "products/a.webp" comes back as full media URL; missing doc → {}
def test_banners_and_testimonials_published_only(anon)
def test_catalog_ignores_bad_authorization_header(anon) # "Authorization: Bearer junk" still 200
```

- [ ] **Step 2: FAIL → Step 3: Implement** (reuse `uploads.refs.doc_to_urls` and the content serializers) **→ Step 4: PASS, suite green → Step 5: Commit** `feat(store): public catalogue and content endpoints`.

### Task 5: Quote engine and `/cart/quote`

**Files:** Create `store/pricing.py`, `store/views/cart.py`; Modify `store/urls.py`; Test `tests/test_store_pricing.py` (golden cases), `tests/test_store_quote.py`

**Interfaces:**
- `store.pricing.ShippingMethod` dataclass `(id, label, fee, free_above, eta)`; `store_settings() -> tuple[list[ShippingMethod], int]` (methods + GST percent from the `settings` ContentDocument, defaults `[ShippingMethod("standard", "Standard Delivery", 9900, 299900, "5–8 business days")]`, `5`).
- `store.pricing.build_quote(items: list[dict], *, products: dict[str, Product], coupon: Coupon | None, coupon_code: str | None, user_redemptions: int, coupon_uses: int, shipping_method: ShippingMethod | None, tax_percent: int, now: datetime, allow_demo: bool) -> dict` returning the website `Quote` (camelCase keys) — exact port of `pricing.ts` `buildQuote`, `coupons.ts` `evaluateCoupon` (with `usedCount` replaced by `coupon_uses`), `catalog-rules.ts` `validateCartLine`/`effectivePrice`/`MAX_QTY_PER_LINE = 10`, `money.ts` `percentOf` (copy its rounding).
- `store.pricing.parse_items(raw) -> list[dict]` raises `ValidationError` unless a list of ≤ 50 objects with string `productId`, string `variantId`, int `quantity` (bool rejected).
- `store.pricing.coupon_usage(coupon, user) -> tuple[int, int]` → (customer's redemptions, total uses) per the spec: paid states + live holds; total = `used_count` + live holds.
- `store.pricing.quote_for(user, items, coupon_code, shipping_method_id, *, lock_coupon=False) -> tuple[dict, ShippingMethod, Coupon | None]` — loads products, coupon (`code__iexact`, `select_for_update` when `lock_coupon`), method rules: `None`/`""` → first method; unknown id → `ValidationError("Please choose a delivery option.")`.
- Route `cart/quote` (POST, optional store auth: authenticate if a valid token is present, otherwise anonymous).

- [ ] **Step 1: Failing tests.** Port every case from `../zebelladesign-web/src/lib/commerce/pricing.test.ts`, `coupons.test.ts`, `catalog-rules.test.ts` into `tests/test_store_pricing.py` with identical inputs and expected numbers/messages (one pytest per TS `it`). Plus in `test_store_quote.py`:

```python
def test_quote_endpoint_shape(anon)          # {"quote": {...Quote keys...}, "configured": True}
def test_missing_method_uses_first(anon)     # shipping == 9900 for a ₹1,000 bag
def test_unknown_method_400(anon)            # error "Please choose a delivery option."
def test_quote_rejects_malformed_items(anon) # items="x", [{"quantity":"2"}], 51 lines, body [] → 400 {error}
def test_per_customer_limit_counts_live_holds(...)  # customer with one awaiting_payment unexpired order using ONEUSE (perUserLimit 1) → couponError "You have already used this coupon."
def test_expired_hold_does_not_count(...)
def test_demo_product_blocked_unless_allowed(settings, anon)
```

- [ ] **Step 2: FAIL → Step 3: Implement → Step 4: PASS, suite green → Step 5: Commit** `feat(store): server quote engine and cart quote endpoint`.

### Task 6: Account cart

**Files:** Modify `store/views/cart.py`, `store/urls.py`; Test `tests/test_store_cart.py`

**Interfaces:** Route `cart` GET → `{items, couponCode}` (empty `{items: [], couponCode: ""}` when none); PUT `{items, couponCode}` → `{ok: true}`, items via `parse_items`, `couponCode` string ≤ 60, stored upper-cased stripped. `store.cart.remove_lines(user, items: list[dict]) -> None` (subtract quantities per `(productId, variantId)`, drop lines at ≤ 0) — used by Task 10.

- [ ] **Step 1: Failing tests:** `test_cart_round_trip`, `test_cart_requires_sign_in` (401), `test_cart_is_per_customer`, `test_cart_rejects_malformed_items`, `test_remove_lines_keeps_other_lines`.
- [ ] **Step 2–4: FAIL → implement → PASS, suite green. Step 5: Commit** `feat(store): account cart`.

### Task 7: Order fields, customer order views, tracking

**Files:** Modify `orders/models.py` (+ migration), `store/urls.py`; Create `store/serializers/orders.py`, `store/views/orders.py`; Test `tests/test_store_orders.py`

**Interfaces:**
- New fields: `Order.billing_address JSON default=dict`, `Order.shipping_method_id CharField(40, blank)`, `Order.idempotency_key CharField(64, blank, db_index)`, `Order.hold_expires_at DateTimeField(null)`; `OrderItem.list_price PositiveIntegerField(default=0)`.
- `orders.ids.new_order_id() -> str` → `"ZB-"` + 8 chars from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` via `secrets`, retried on collision.
- `store.serializers.orders.public_order(o: Order) -> dict`: website `Order` shape; `billingAddress` falls back to shipping when empty; `currency "INR"`, `paymentProvider "razorpay"`; `refund` = latest non-failed `Refund` or omitted; no `notes`.
- Routes: `orders` GET → `{orders}` (own, newest first, max 100); `orders/<id>` GET (own or 404 "Order not found."); `orders/track` POST `{orderId, email}` → `{orderId, status, placedAt, items:[{name,size,color,quantity}], tracking}`; mismatch → 404 "We couldn't find an order with those details." (same for wrong id and wrong email); throttle `store_track`.
- `store.views.orders` calls `store.checkout.expire_if_due(order)` (from Task 11; until then a no-op stub defined in `store/checkout.py`).

- [ ] **Step 1: Failing tests:** `test_order_list_own_only`, `test_order_detail_shape_matches_website_type`, `test_order_detail_other_customer_404`, `test_track_matches_case_insensitive_email`, `test_track_wrong_email_and_wrong_id_same_404`, `test_refund_shown_is_latest_non_failed`, `test_admin_order_endpoints_unchanged` (existing admin detail still includes notes).
- [ ] **Step 2–4. Step 5: Commit** `feat(store): customer orders and order tracking`.

### Task 8: Gateway: create orders, fetch payments, signatures

**Files:** Modify `orders/gateway.py`; Test `tests/test_gateway_payments.py`

**Interfaces:**
- `@dataclass PaymentInfo(id: str, order_id: str, amount: int, status: str)`.
- `Gateway.create_order(amount: int, receipt: str, notes: dict) -> str` (Razorpay order id); `Gateway.fetch_payment(payment_id: str) -> PaymentInfo`; `Gateway.capture(payment_id: str, amount: int) -> PaymentInfo`; `Gateway.verify_payment_signature(order_id: str, payment_id: str, signature: str) -> bool`; module function `verify_webhook_signature(body: bytes, signature: str) -> bool` (HMAC-SHA256 hex with `RAZORPAY_WEBHOOK_SECRET`; empty secret → False).
- `orders.gateway.payment_mode() -> "live" | "test"` (`RAZORPAY_KEY_ID.startswith("rzp_live_")`); `orders.gateway.public_key() -> str`.
- Razorpay errors map to `GatewayRejected` / `GatewayError` exactly like refunds.
- `FakeGateway`: `create_order` → `"order_fake_<hex>"`; `fetch_payment` returns `PaymentInfo(id, order_id=<stored>, amount=<stored>, status="captured")` using an in-process dict filled by a test helper `FakeGateway.payments[payment_id] = PaymentInfo(...)`; `verify_payment_signature` true iff signature == `"fake_sig:" + order_id + "|" + payment_id`.

- [ ] **Step 1: Failing tests:** signature verification with a known key/secret pair computed in the test (`hmac.new(secret, f"{order}|{payment}")`), wrong signature false; webhook signature true/false/empty-secret false; `payment_mode` from key prefix; Razorpay client calls mocked with `unittest.mock` for `create_order` mapping `BadRequestError` → `GatewayRejected`, `ServerError` → `GatewayError`.
- [ ] **Step 2–4. Step 5: Commit** `feat(orders): gateway support for creating and confirming payments`.

### Task 9: Checkout and retry

**Files:** Create `store/checkout.py`, `store/views/checkout.py`; Modify `store/urls.py`; Test `tests/test_store_checkout.py`, `tests/test_store_checkout_concurrency.py`

**Interfaces:**
- `store.checkout.start_checkout(user, data: dict) -> dict` → `PaymentSession` `{orderId, providerOrderId, amount, currency: "INR", publicKey, mode, email}`.
- `store.checkout.retry(user, order_id: str) -> dict` (same session shape).
- `store.checkout.payment_session(order) -> dict`.
- `store.checkout.release_hold(order, reason: str) -> None` (locks order; if `awaiting_payment`: `reserved -= q` per line, fulfillment `cancelled`, `cancel_reason`, payment `failed` unless already `paid`).
- Routes `checkout` (POST), `checkout/retry` (POST); both `CustomerView`.

Algorithm for `start_checkout` (fixed by the spec):
1. Validate `email`, `shippingAddress`, optional `billingAddress` (same address rules as Task 2), `idempotencyKey` (1–64 chars `[A-Za-z0-9_-]`).
2. If an order of this user with that key is `awaiting_payment` and `hold_expires_at > now` → return its session (via `retry` path so a missing Razorpay order gets created).
3. `transaction.atomic`: `quote_for(..., lock_coupon=True)`; if `not quote["valid"]` → 400 first line issue; if `couponError` → 400 that message; lock variants `select_for_update()` ordered by `(product_id, key)`; re-check availability; `reserved += q`; create order + items (`unit_price`, `list_price`, `line_total`, snapshots) with totals from the quote, `hold_expires_at = now + PAYMENT_HOLD_MINUTES`, `payment_mode = payment_mode()`.
4. After commit: `create_order(total, order.id, {"orderId": order.id})`; on `GatewayRejected`/`GatewayNotConfigured` → `release_hold(order, "Payment could not be started")`, 502 "We couldn't start your payment. Please try again."; on `GatewayError` → keep the hold, 502 same message (retry will create it); on success save `provider_order_id`.

- [ ] **Step 1: Failing tests:**

```python
def test_checkout_creates_held_order_and_session(...)   # 200 session keys; order awaiting_payment; variant.reserved == q; stock unchanged
def test_checkout_uses_current_price_not_earlier_quote(...)  # quote at 2500.00, admin sets price 3000.00, checkout amount == new total
def test_same_key_returns_same_order(...)
def test_same_key_after_expiry_creates_new_order(...)
def test_checkout_refuses_invalid_bag(...)              # sold out → 400 "Sold out."
def test_checkout_refuses_coupon_error(...)
def test_checkout_rejects_bad_address(...)              # 400 fields.pincode
def test_gateway_rejection_releases_hold(...)           # reserved back to 0, order cancelled, 502
def test_gateway_unknown_keeps_hold(...)
def test_retry_returns_session_and_creates_missing_provider_order(...)
def test_retry_refused_after_expiry_or_when_paid(...)
def test_retry_other_customer_404(...)
# concurrency file (transaction=True, two threads, like tests/test_concurrency.py):
def test_two_shoppers_last_unit_one_wins(...)           # stock 1: exactly one 200, one 400 "Sold out."; reserved == 1
def test_one_use_coupon_two_concurrent_checkouts(...)   # usageLimit 1: exactly one succeeds with the coupon
```

- [ ] **Step 2–4. Step 5: Commit** `feat(store): checkout with stock holds, idempotency and retry`.

### Task 10: Payment confirmation: verify, webhook, mark paid

**Files:** Create `store/payments.py`, `store/views/payments.py`; Modify `store/urls.py`, `store/emails.py` (order confirmation); Test `tests/test_store_payments.py`, `tests/test_store_payments_concurrency.py`

**Interfaces:**
- `store.payments.mark_paid(order_id: str, payment: PaymentInfo) -> Order` — idempotent, `select_for_update` on the order then variants (same ordering as Task 9). Normal path per spec step 4 (inventory movement reason `"order paid"`, `actor` `"store"`, `sold_count += q`, coupon `used_count += 1` with the coupon row locked, `store.cart.remove_lines`, confirmation email via `transaction.on_commit`). Late path per spec step 7 (order already cancelled by expiry): if every line is available, re-take stock (`stock -= q` directly) and set fulfillment `processing`; else payment `paid`, fulfillment stays `cancelled`, add `OrderNote(text="Paid after the hold expired and stock ran out — refund or restock.", by="store")`.
- `store.payments.confirm_from_browser(user, data) -> dict` → `{state: "paid" | "pending"}`: order must be the user's (404); verify signature (400 "We couldn't confirm this payment."); `fetch_payment`; require `order_id == provider_order_id` and `amount == order.total` (400 same message); status `captured` → mark paid; `authorized` → `capture` then mark paid; otherwise `{state: "pending"}`.
- `store.payments.handle_webhook(body: bytes, signature: str) -> None`: invalid signature → 400; events `payment.captured`, `order.paid` → find order by `provider_order_id` (unknown → ignore), check amount, `mark_paid`; `payment.failed` → set `payment_status="failed"` only if still `created`/`pending` (hold kept); others ignored.
- Routes `checkout/verify` (CustomerView), `payments/razorpay-webhook` (StoreView, raw body; CSRF not applicable to DRF without session auth).

- [ ] **Step 1: Failing tests:** `test_verify_marks_paid_and_takes_stock` (stock −q, reserved −q, movement row, soldCount, couponUsed +1, order processing/paid, cart lines removed, 1 email in mailoutbox); `test_verify_bad_signature_400_nothing_changes`; `test_verify_amount_mismatch_400`; `test_verify_other_customer_404`; `test_verify_authorized_payment_is_captured`; `test_verify_pending_payment_returns_pending`; `test_webhook_bad_signature_400`; `test_webhook_marks_paid`; `test_verify_then_webhook_is_one_payment`; `test_webhook_then_verify_is_one_payment`; `test_payment_failed_webhook_keeps_hold`; `test_late_payment_with_stock_available_is_fulfilled`; `test_late_payment_without_stock_gets_staff_note`; concurrency: `test_concurrent_verify_and_webhook_take_stock_once` (transaction=True, two threads); `test_admin_cancel_paid_store_order_restocks` (existing admin cancel on a store-paid order returns stock).
- [ ] **Step 2–4. Step 5: Commit** `feat(store): payment verification, Razorpay webhook and mark paid`.

### Task 11: Hold expiry

**Files:** Modify `store/checkout.py` (replace the Task 7 stub); Create `store/management/commands/expire_holds.py`; Test `tests/test_store_expiry.py`

**Interfaces:** `store.checkout.expire_if_due(order) -> Order` (if `awaiting_payment` and `hold_expires_at <= now` → `release_hold(order, "Payment not completed")`, return refreshed order); `expire_holds` command prints `Released N expired holds.`; `retry` and `/orders`, `/orders/<id>` call `expire_if_due`; `start_checkout` step 2 treats expired as dead.

- [ ] **Step 1: Failing tests:** `test_command_releases_only_expired_unpaid`; `test_reading_order_expires_it`; `test_expired_hold_frees_stock_for_next_shopper`; `test_expiry_never_touches_paid_orders`.
- [ ] **Step 2–4. Step 5: Commit** `feat(store): release expired payment holds`.

### Task 12: Contact messages and newsletter

**Files:** Create `store/views/forms.py`; Modify `content/models.py` (+ `ContactMessage`, newsletter unique email; migration with data step: lower-case all emails, delete duplicates keeping the oldest, then add `UniqueConstraint(Lower("email"))`), `content/views.py` + `content/urls.py` (admin `GET /api/admin/messages`, `HasPerm("content:write")`, capped list), `store/urls.py`; Test `tests/test_store_forms.py`

**Interfaces:** `ContactMessage(id uuid, name, email, topic, message, created_at)`. Routes `contact` POST `{name, email, topic, message, company}`: name ≥ 2, valid email, message ≥ 10 and ≤ 5000, topic ≤ 100; honeypot non-empty → `{ok: true}`, nothing stored; else store, email `STORE_CONTACT_EMAIL` if set, `{ok: true}`; throttle `store_contact`. `newsletter` POST `{email, consent, company}`: consent must be true (400 "Please tick the consent box to subscribe."); honeypot → `{status: "subscribed"}` nothing stored; existing → `{status: "already_subscribed"}`; new → stored with `source="website"`, `{status: "subscribed"}`; throttle `store_newsletter`.

- [ ] **Step 1: Failing tests:** `test_contact_stores_message`, `test_contact_honeypot_stores_nothing`, `test_contact_validation`, `test_staff_can_list_messages_customers_cannot`, `test_newsletter_subscribe_and_repeat`, `test_newsletter_case_insensitive_duplicate`, `test_newsletter_requires_consent`, `test_newsletter_honeypot`, `test_migration_dedupes_existing_subscribers` (use `django_db_migrator`-free approach: call the migration's data function directly on rows created in the test).
- [ ] **Step 2–4. Step 5: Commit** `feat(store): contact messages and newsletter sign-up`.

### Task 13: Seed defaults, docs, end-to-end check

**Files:** Modify `core/management/commands/seed_basics.py`, `tests/test_seed_basics.py`, `.env.example`, `README.md` (backend: storefront section — `NEXT_PUBLIC_API_URL=http://localhost:8000/api/store`, Razorpay test keys, webhook secret, `expire_holds` cron line, fake gateway limits); `deploy/.env.example` (`SITE_URL`, `RAZORPAY_WEBHOOK_SECRET`, `STORE_CONTACT_EMAIL`, email settings, `CORS_ORIGINS` adds the website domain); `deploy/DEPLOY.md` (cron for `expire_holds`, webhook URL `https://<api>/api/store/payments/razorpay-webhook`). `.claude/launch.json` in the parent folder: add `web` (`npm --prefix zebelladesign-web run dev`, port 3000).

**Interfaces:** `seed_basics` sets `settings` document `shippingMethods` and `taxInclusiveRatePercent` only if absent (keeps CMS edits).

- [ ] **Step 1: Failing test:** `test_seed_basics_adds_shipping_defaults_once` (absent → written; edited value kept on second run).
- [ ] **Step 2–4. Then full suite `pytest -q`** → all green (571 + new).
- [ ] **Step 5: Manual end-to-end.** Create `zebelladesign-web/.env.local` with `NEXT_PUBLIC_API_URL=http://localhost:8000/api/store` (untracked; check `git status` there shows nothing), `npm install`, start api + web. In the browser: home renders with CMS content, shop lists a published product added through the CMS, sign up, add to bag, apply a coupon, checkout through to the Razorpay window (complete payment only if Razorpay test keys are configured), order appears in "My orders" and in the admin panel. Record what was and wasn't exercised.
- [ ] **Step 6: Commit** `feat(store): seed shipping defaults and storefront docs`.
