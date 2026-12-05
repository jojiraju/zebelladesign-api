import pytest
from django.urls import get_resolver, resolve
from django.urls.resolvers import URLResolver

from accounts.permissions import can

UUID = "7b1f3a52-0000-4000-8000-000000000000"
A = "/api/admin"
STAFF = "any-staff"
UPLOADS = ("catalog:write", "content:write")

MATRIX = [
    ("get", f"{A}/products", STAFF),
    ("get", f"{A}/products/{UUID}", STAFF),
    ("post", f"{A}/products", "catalog:write"),
    ("put", f"{A}/products/{UUID}", "catalog:write"),
    ("patch", f"{A}/products/{UUID}", "catalog:write"),
    ("get", f"{A}/categories", STAFF),
    ("get", f"{A}/categories/x", STAFF),
    ("post", f"{A}/categories", "catalog:write"),
    ("put", f"{A}/categories/x", "catalog:write"),
    ("patch", f"{A}/categories/x", "catalog:write"),
    ("delete", f"{A}/categories/x", "catalog:write"),
    ("get", f"{A}/collections", STAFF),
    ("get", f"{A}/collections/x", STAFF),
    ("post", f"{A}/collections", "catalog:write"),
    ("put", f"{A}/collections/x", "catalog:write"),
    ("delete", f"{A}/collections/x", "catalog:write"),
    ("get", f"{A}/banners", "content:write"),
    ("get", f"{A}/banners/{UUID}", "content:write"),
    ("post", f"{A}/banners", "content:write"),
    ("delete", f"{A}/banners/{UUID}", "content:write"),
    ("get", f"{A}/advertisements", "content:write"),
    ("get", f"{A}/advertisements/{UUID}", "content:write"),
    ("post", f"{A}/advertisements", "content:write"),
    ("delete", f"{A}/advertisements/{UUID}", "content:write"),
    ("get", f"{A}/testimonials", "content:write"),
    ("get", f"{A}/testimonials/{UUID}", "content:write"),
    ("post", f"{A}/testimonials", "content:write"),
    ("get", f"{A}/coupons", "coupons:write"),
    ("get", f"{A}/coupons/{UUID}", "coupons:write"),
    ("post", f"{A}/coupons", "coupons:write"),
    ("delete", f"{A}/coupons/{UUID}", "coupons:write"),
    ("get", f"{A}/content/homepage", "content:write"),
    ("put", f"{A}/content/homepage", "content:write"),
    ("get", f"{A}/content/settings", "content:write"),
    ("put", f"{A}/content/settings", "content:write"),
    ("post", f"{A}/inventory", "inventory:write"),
    ("get", f"{A}/inventory/movements", "inventory:write"),
    ("get", f"{A}/orders", "orders:read"),
    ("get", f"{A}/orders/ZB-0", "orders:read"),
    ("patch", f"{A}/orders/ZB-0", "orders:fulfil"),
    ("post", f"{A}/orders/ZB-0/refund", "orders:refund"),
    ("get", f"{A}/users", "customers:read"),
    ("post", f"{A}/users", "roles:manage"),
    ("get", f"{A}/stats/daily", "analytics:read"),
    ("get", f"{A}/events", "analytics:read"),
    ("get", f"{A}/newsletter", "roles:manage"),
    ("get", f"{A}/messages", "content:write"),
    ("get", f"{A}/audit-logs", "audit:read"),
    ("post", f"{A}/uploads", UPLOADS),
    ("delete", f"{A}/uploads", UPLOADS),
]


def allowed(role, perm):
    if perm == STAFF:
        return role in ("admin", "editor", "fulfillment")
    perms = perm if isinstance(perm, tuple) else (perm,)
    return any(can(role, p) for p in perms)


@pytest.mark.parametrize("method,path,perm", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
def test_anonymous_is_401(anon, method, path, perm):
    assert getattr(anon, method)(path, {}).status_code == 401


@pytest.mark.parametrize("role", ["admin", "editor", "fulfillment", None])
@pytest.mark.parametrize("method,path,perm", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
def test_role_access(api_as, role, method, path, perm):
    code = getattr(api_as(role), method)(path, {}).status_code
    if allowed(role, perm):
        assert code not in (401, 403), f"{role} should reach {method} {path}, got {code}"
    else:
        assert code == 403, f"{role} should be refused {method} {path}, got {code}"


def _leaves(patterns, prefix=""):
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _leaves(p.url_patterns, route)
        else:
            yield route, p.callback


def test_every_admin_route_is_in_the_matrix():
    covered = {resolve(path).func for _, path, _ in MATRIX}
    missing = [route for route, cb in _leaves(get_resolver().url_patterns) if route.startswith("api/admin/") and cb not in covered]
    assert missing == []
