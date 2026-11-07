# Zebella API

Django REST Framework backend for the Zebella admin panel (`zebelladesign-cms`).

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

Deployment is described in `deploy/DEPLOY.md`.
