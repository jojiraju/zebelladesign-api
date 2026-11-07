from rest_framework.permissions import BasePermission

_ALL = [
    "content:write", "catalog:write", "orders:read", "orders:fulfil", "orders:refund", "inventory:write",
    "coupons:write", "customers:read", "analytics:read", "audit:read", "roles:manage",
]

# Same table as src/lib/permissions.ts in the panel. This copy is the one that is enforced.
ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": _ALL,
    "editor": ["content:write", "catalog:write", "coupons:write", "analytics:read", "orders:read"],
    "fulfillment": ["orders:read", "orders:fulfil", "inventory:write", "customers:read"],
}


def can(role: str | None, perm: str) -> bool:
    return perm in ROLE_PERMISSIONS.get(role or "", [])


class IsStaffRole(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in ROLE_PERMISSIONS)


def HasPerm(*perms: str) -> type[BasePermission]:
    """A permission class that passes when the user's role has any of the listed permissions."""

    class _HasPerm(BasePermission):
        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and any(can(user.role, p) for p in perms))

    _HasPerm.__name__ = "HasPerm(" + ",".join(perms) + ")"
    return _HasPerm
