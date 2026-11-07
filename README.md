# Zebella API

Django REST Framework backend for the Zebella admin panel (`zebelladesign-cms`).

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
cp .env.example .env
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py seed_demo --password CHOOSE_ONE
.venv/Scripts/python manage.py runserver 8000
.venv/Scripts/python -m pytest -m "not postgres"
```

Deployment is described in `deploy/DEPLOY.md`.
