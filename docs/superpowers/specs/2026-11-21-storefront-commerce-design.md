# Storefront and commerce backend — design

Date: 2026-11-21. Repos: `zebelladesign-api` (changes here), `zebelladesign-web` (Next.js storefront, unchanged except its env file), `zebelladesign-cms` (admin panel, unchanged unless noted).

## Intent

The customer website (`zebelladesign-web`, master @ 94236c2) is finished and today runs on built-in sample data. The owner wants it to run on our DRF backend so a shopper can browse, sign up, keep a cart, apply a coupon, pay with Razorpay and follow their order, while staff manage everything in the existing admin panel. This is phase 2 + 3 of the project (storefront API and commerce). The system is being built, not launched: everything must work on a laptop against PostgreSQL; going live is later.

## Decisions taken with the owner

- **The website's contract is fixed.** The backend implements exactly what the website calls, with the shapes in `zebelladesign-web/src/lib/types.ts`, `src/lib/content.ts`, `src/lib/api/*.ts`, `src/lib/mock/api.ts` and the README table. The only website change allowed is its env file. Where the website and our existing admin API differ, the storefront endpoints adapt.
- **Email:** printed to the backend log locally (Django console backend). A real provider is configured before launch, by settings only.

## Goals

1. Every endpoint the website calls exists and returns the shape it expects (list in "Endpoints").
2. Prices, discounts, shipping and tax are computed on the server with the website's exact rules; the charged amount always equals the server quote.
3. Stock can't be oversold: units are held while a shopper pays and taken only when payment is confirmed.
4. A payment counts only after the backend has checked it with Razorpay (signature + fetch), from the browser callback or the Razorpay webhook, whichever comes first, exactly once.
5. Paid orders appear in the admin panel and flow through the existing packing/shipping/refund/cancel features unchanged.

## Non-goals

Guest checkout (the website requires sign-in to pay). Email address verification (endpoint answers ok, nothing is enforced). A real email provider. Courier integration, GST invoices, customer-initiated returns or refunds. Pushing cache refreshes to the website (it re-fetches on its own revalidate interval). New admin-panel screens, except that contact messages must be readable by staff through the admin API (a panel page is a follow-up).

## Anti-goals (would be failures even if everything "works")

- Charging an amount the shopper didn't see in the quote, or trusting any price or total sent by the browser.
- Two shoppers getting the last unit.
- Marking an order paid because the browser said so.
- A customer seeing anyone else's order, address or cart.
- A customer token working on admin endpoints, or a staff token on customer endpoints.
- Breaking any existing admin endpoint or its 571 tests.

## Constraints

Django 5.2 / DRF / PostgreSQL 17 only, as in phase 1. Money in integer paise; timestamps to the website in epoch ms (the website accepts ISO or ms; use ms like the admin API). Existing conventions in this repo stay (services module per app, audit log for staff actions, `get_gateway()` as the only Razorpay access, `FakeGateway` refused when DEBUG is off). Tests run on PostgreSQL.

## Approaches considered

- **A. Backend matches the website exactly (chosen by the owner).** New storefront endpoints with the website's paths, payloads, plain-list responses and `{error, code}` errors. The website team changes nothing but `NEXT_PUBLIC_API_URL`. Cost: a second error format and a second token type in the backend.
- **B. Change both sides** to one shared convention. Cleaner backend, but edits another developer's finished code and risks merge clashes. Rejected.
- Rejected outright: a separate storefront service (two backends to run for no benefit), and reusing the admin endpoints for the website (their shapes, paging and permissions don't fit).

## Design

### Mounting and errors

- All storefront endpoints live under **`/api/store/`**. The website is configured with `NEXT_PUBLIC_API_URL=http://localhost:8000/api/store`, so its `/auth/login` becomes `/api/store/auth/login` and never collides with the staff `/api/auth/login`.
- Errors from `/api/store/*` use `{"error": "<customer-safe message>", "code": "<CODE>"}` (plus `"fields": {name: message}` for validation errors). Implemented by branching in `core.exceptions.api_exception_handler` on the request path; admin errors keep `{message, errors}`.
- CORS adds `http://localhost:3000` (website dev server) to the local defaults and `.env.example`.
- New app **`store`** holds the storefront views, serializers, quote engine and checkout services; it reads models from `catalog`, `content`, `orders`, `accounts`.

### Customer accounts and sessions

- `User` gains `username` (unique, case-insensitive, nullable so staff rows stay valid). Register takes `{name, username, email, password}`; username 3–30 chars of letters, digits, `.`, `_`; Django password validators apply. Login takes `{username, password}` where `username` may be the username or the email.
- **Session token:** the website keeps one token in localStorage and has no refresh flow, so customers get an **opaque random token** stored hashed in a `CustomerSession` table (user, token hash, created, expires = 30 days, last used). Logout deletes the row; a password reset deletes all of the user's rows. A store authentication class accepts only these tokens; the admin JWT authenticator ignores them and vice versa.
- **Staff accounts can't sign in to the store** (login answers "Use a customer account to shop."). The store authentication class also rejects any user with a role **on every request**, and `set_role` deletes that user's store sessions. *(Call.)* Staff wanting to test buy with a separate customer account. Customers (role null) can't use admin endpoints (already true).
- Responses: login/register → `{token, user, profile}`; `GET /auth/me` → `{user, profile}`; `user` = `{id, username, email, phone, displayName}`.
- `CustomerProfile` (one per user): `display_name`, `phone`, `addresses` (list, max 10, each the website's `Address` plus `id`, `label`), `wishlist` (product ids, max 200). `PATCH /me/profile` merges only those keys (validated) and returns the profile.
- **Password reset:** `POST /auth/password-reset {identifier}` always answers 200; if an active customer matches, emails a link `{SITE_URL}/reset-password?token=<uid.token>` using Django's token generator (valid 1 day, invalidated by the password change). `POST /auth/password-reset/confirm {token, password}` sets the password and ends all sessions. `POST /auth/resend-verification` answers ok.
- Throttles (per IP): login 5/min, register 5/hour, password reset 5/hour, track 10/min, contact 5/hour, newsletter 10/hour.

### Public catalogue and content (no sign-in)

- `GET /catalog/products` → plain array of **published** products in the website's `Product` shape. Each variant: `id` = variant key, `stock` = available units (stock − reserved), `reserved` = 0. Demo products are included with `isDemo: true` (the website refuses to sell them unless allowed). Images/video as URLs.
- `GET /catalog/categories`, `/catalog/collections` → visible only, ordered. `GET /products/by-ids?ids=a,b` → `{products}` (published only, max 100 ids).
- `GET /content/settings`, `/content/homepage` → the stored CMS documents as URLs (same conversion the admin uses), or `{}`. `GET /content/banners` → published banners; `GET /content/testimonials` → published testimonials.
- The quote engine reads `shippingMethods` and `taxInclusiveRatePercent` from the settings document, falling back to the website's defaults (`standard`, ₹99, free above ₹2,999, "5–8 business days"; GST 5%) when unset.

### Pricing: the quote

- `POST /cart/quote {items, couponCode?, shippingMethodId?}` → `{quote, configured: true}`. Public; when signed in, per-customer coupon limits use that customer's history.
- One Python function `build_quote(...)` ports `src/lib/commerce/pricing.ts`, `coupons.ts`, `catalog-rules.ts` and `money.ts` exactly: effective price (sale price only when lower and > 0), line checks (published, not demo unless `ALLOW_DEMO_PURCHASES`, quantity 1–10, variant exists, available stock), coupon rules and messages, shipping fee with free-above on the discounted amount, GST contained in the total, `freeShippingRemaining`, `valid`. Customer-facing messages are copied verbatim. The website's unit tests for these files are ported as golden cases.
- A coupon's "prior redemptions" = this customer's orders with that code that are paid (`paid`, `refund_pending`, `refunded`) **or still holding stock** (`awaiting_payment`, hold not expired). The total usage limit likewise counts `used_count` plus live holds. *(Builder-check call: holds count, so a one-use coupon can't be paid twice.)* Checkout locks the coupon row while it re-checks this; the quote checks it without locking.

### Cart

- `Cart` (one per customer): `items` (list of `{productId, variantId, quantity}`, max 50 lines, validated shape only) and `coupon_code`. `GET /cart` → `{items, couponCode}`; `PUT /cart` replaces both and answers `{ok: true}`. Prices are never stored in the cart.

### Checkout and payment

Order fields added: `billing_address` (JSON), `shipping_method_id`, `idempotency_key` (unique per user when set), `hold_expires_at`; `OrderItem.list_price`. Order ids look like `ZB-` + 8 uppercase letters/digits.

1. **`POST /checkout`** (signed in) `{items, couponCode?, idempotencyKey, email, shippingAddress, billingAddress?, shippingMethodId}`:
   - Same user + same key + that order still `awaiting_payment` with a live hold → return its payment session (no second order). If that order is cancelled or expired, create a new order (the website reuses a key while the bag is unchanged, so a shopper returning after 30 minutes must get a fresh order). The key is unique per user **among live orders only** (enforced in the transaction, not a DB constraint). *(Call.)*
   - Validate addresses (website's address rules), build the quote; refuse if `valid` is false or the coupon has an error (400 with the quote's message).
   - In one transaction: lock the variants in a fixed order, re-check availability, add to `reserved`, create the order (`awaiting_payment`, payment `created`, items as snapshots, totals from the quote, `hold_expires_at` = now + 30 min, `payment_mode` = `live` when the key id starts with `rzp_live_`, else `test`).
   - Unknown `shippingMethodId` → 400 "Please choose a delivery option."; missing → the first configured method. *(Call: the website's pure function treats a missing method as free shipping; the server must not.)*
   - Then create the Razorpay order (amount = total, receipt = order id). On a definite failure: release the hold, cancel the order, answer 502 "We couldn't start your payment…". On an unknown outcome the order stays held; retry handles it.
   - Answer the website's `PaymentSession`: `{orderId, providerOrderId, amount, currency: "INR", publicKey, mode, email}`.
2. **`POST /checkout/verify`** `{orderId, razorpay_payment_id, razorpay_order_id, razorpay_signature}` (owner only): check the HMAC signature with the key secret, then fetch the payment from Razorpay and require matching order id, amount and status `captured` (or `authorized`, then capture). On success run **mark paid** and answer `{state: "paid"}`; if Razorpay hasn't settled yet answer `{state: "pending"}`; a bad signature or mismatch answers 400.
3. **Webhook** `POST /api/store/payments/razorpay-webhook` (no auth): verify `X-Razorpay-Signature` with `RAZORPAY_WEBHOOK_SECRET`; on `payment.captured` / `order.paid` run mark paid; on `payment.failed` set payment status `failed` but keep the hold until it expires (so retry works). Always 200 for verified events we ignore.
4. **Mark paid** (one function, idempotent, row-locked): if already paid, do nothing. Else set payment `paid`, fulfillment `processing`, `paid_at`, `provider_payment_id`; for each line move units from `reserved` to sold (`stock −= q`, `reserved −= q`, inventory movement "order paid" with the order id); `sold_count += q`; coupon `used_count += 1`; remove the ordered lines from the customer's server cart (subtract quantities; other lines stay, matching the website's `consumeCheckout`) *(call)*; send the confirmation email (after commit).
5. **`POST /checkout/retry {orderId}`** (owner): allowed while `awaiting_payment` and the hold hasn't expired; returns a payment session for the same Razorpay order (creating it if step 1 never got one).
6. **Hold expiry:** an unpaid order past `hold_expires_at` is cancelled ("Payment not completed"), its hold released, payment `failed`. Done by a management command `expire_holds` (run every few minutes by cron on the server, by hand locally) and lazily whenever such an order is read or retried.
7. **Payment after expiry** (verify or webhook arrives late): take the stock if still available and mark paid; if not, still record the payment as `paid`, leave fulfillment `cancelled`, and add an order note "Paid after the hold expired and stock ran out — refund or restock." so staff decide. Never lose a recorded payment.
8. **Local payments:** the website opens Razorpay's real checkout window, so an end-to-end local payment needs Razorpay **test-mode** keys (free; no business approval needed). `FakeGateway` gains `create_order`, `fetch_payment` and a fake signature check; with it the API works end to end (used by automated tests and API-level manual checks) but the website's payment window can't open, which the README states. *(Call.)*

Existing admin behaviour stays: cancelling a paid order restocks; cancelling an awaiting-payment order releases the hold (already implemented in `orders/services._release_stock`); refunds as today.

### Orders, tracking, forms

- `GET /orders` → `{orders}` for the signed-in customer, newest first, max 100. `GET /orders/:id` → the order in the website's `Order` shape if it's theirs, else 404. Staff notes are not exposed (`notes` omitted). `refund` = the latest refund attempt that isn't `failed` (`{id, amount, status, at, reason}`), or absent. Variant `stock` in the public product is available units with `reserved: 0`; the website's `stock − reserved` still yields availability.
- `POST /orders/track {orderId, email}` (public): if the id and email match (case-insensitive) → `{orderId, status, placedAt, items: [{name, size, color, quantity}], tracking}`; otherwise the same 404 message for both cases.
- `POST /contact {name, email, topic, message, company}` (`company` is a honeypot: non-empty → answer ok, store nothing) → stored as `ContactMessage` (name, email, topic, message, created) and emailed to the store contact address if set; `{ok: true}`. Staff read them at `GET /api/admin/messages` (permission `content:write`).
- `POST /newsletter {email, consent, company}`: `company` is a honeypot (non-empty → answer ok, store nothing); consent required; answers `{status: "subscribed" | "already_subscribed"}`; email stored lower-case, unique (a migration lower-cases existing rows and drops duplicates, keeping the oldest, before adding the constraint).

### Settings and seed

New settings: `SITE_URL` (default `http://localhost:3000`), `RAZORPAY_WEBHOOK_SECRET`, `ALLOW_DEMO_PURCHASES` (default false; refused true when DEBUG is off), `PAYMENT_HOLD_MINUTES` (30), `EMAIL_BACKEND` (console when DEBUG), `DEFAULT_FROM_EMAIL`, `STORE_CONTACT_EMAIL`. `seed_basics` also writes default shipping methods and tax rate into the settings document if absent.

## Testing

pytest on PostgreSQL, as in phase 1. Per endpoint: shape tests against the website's TypeScript types (field names and types), permission tests (anonymous, other customer, staff token, customer token on admin). Quote: the website's pricing/coupon/catalog-rule tests ported as golden cases. Checkout: idempotency, concurrent last-unit (two transactions, one wins), verify signature/amount mismatches, webhook-before-browser and both-arrive, expiry then late payment, retry. Full admin suite stays green. Final manual check: run the website against the backend locally and click through browse → sign up → cart → coupon → checkout up to the Razorpay window (through payment if test keys are provided).

## Builder-check calls (made by the designer; owner to review)

All lines marked *(call)* above: coupon limits count live holds; idempotency key reuse only for live orders; paid orders remove only their own lines from the server cart; unknown shipping method refused, missing uses the first; payment mode from the key prefix; fake gateway works for the API but not the website's payment window; store tokens refused for any role-holder on every request; contact form fields as the website sends them; latest non-failed refund shown; newsletter duplicates cleaned before the unique constraint.

## Left to the builder

Exact module layout inside `store`, serializer structure, token generation details, how the exception handler detects store requests, migration order, and the wording of messages not fixed by the website.
