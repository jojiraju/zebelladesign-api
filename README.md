# Zebella API

Django REST Framework backend for the Zebella admin panel (`zebelladesign-cms`) and the customer website (`zebelladesign-web`).

It needs PostgreSQL 17 (SQLite isn't supported, because stock and refunds rely on row locks). Create a local role and database once:

```bash
psql -U postgres -h localhost -c "CREATE ROLE zebella LOGIN PASSWORD 'zebella' CREATEDB;" -c "CREATE DATABASE zebella OWNER zebella;"
```

Then set up and run the API:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
cp .env.example .env
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py create_admin --email you@example.com
.venv/Scripts/python manage.py seed_basics
.venv/Scripts/python manage.py runserver 8000
.venv/Scripts/python -m pytest
```

## The customer website

The website's endpoints live under `/api/store/`. In `zebelladesign-web/.env.local` set:

```
NEXT_PUBLIC_API_URL=http://localhost:8000/api/store
```

and make sure `CORS_ORIGINS` in this folder's `.env` includes `http://localhost:3000`.

- **Payments on a laptop:** the website opens Razorpay's real payment window, so paying end to end needs Razorpay **test** keys (`RAZORPAY_KEY_ID=rzp_test_...`, `RAZORPAY_KEY_SECRET`, `PAYMENTS_BACKEND=razorpay`). With `PAYMENTS_BACKEND=fake` everything up to the payment window works, but the window itself can't open.
- **Webhook:** in the Razorpay dashboard add `https://<api domain>/api/store/payments/razorpay-webhook` for `payment.authorized`, `payment.captured`, `order.paid` and `payment.failed`, and put its secret in `RAZORPAY_WEBHOOK_SECRET`. Razorpay can't reach `localhost`, so locally payments are confirmed by the browser only.
- **Unpaid orders** hold stock for `PAYMENT_HOLD_MINUTES` (30). Release expired holds with `manage.py expire_holds` (the server runs it every 5 minutes; reading an order also releases it).
- **Emails** (password reset, order confirmation, contact form) print to this terminal while `DEBUG` is on.

Deployment is described in `deploy/DEPLOY.md`.
