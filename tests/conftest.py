import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _clean_state(db):
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_user():
    from accounts.models import User

    counter = {"n": 0}

    def _make(role=None, **kw):
        counter["n"] += 1
        kw.setdefault("email", f"user{counter['n']}-{role or 'customer'}@example.com")
        kw.setdefault("password", "correct-horse-battery")
        kw.setdefault("name", f"User {counter['n']}")
        return User.objects.create_user(role=role, **kw)

    return _make


@pytest.fixture
def api_as(make_user):
    def _client(role=None, user=None):
        client = APIClient()
        client.force_authenticate(user=user or make_user(role=role))
        return client

    return _client


@pytest.fixture
def anon():
    return APIClient()
