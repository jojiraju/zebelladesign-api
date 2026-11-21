from django.core.exceptions import ImproperlyConfigured


def validate_database(url: str) -> None:
    """Row locks protect stock and refunds, so every environment runs on PostgreSQL."""
    if not url.startswith(("postgres://", "postgresql://")):
        raise ImproperlyConfigured(
            "DATABASE_URL must point at PostgreSQL, for example postgres://zebella:zebella@localhost:5432/zebella."
        )


def validate_runtime(*, debug: bool, secret_key: str, payments_backend: str, allow_demo_purchases: bool = False) -> None:
    """Refuse to start with settings that are only safe for local development."""
    if payments_backend not in {"razorpay", "fake"}:
        raise ImproperlyConfigured("PAYMENTS_BACKEND must be razorpay or fake.")
    if debug:
        return
    if len(secret_key) < 32 or secret_key.startswith("generate-"):
        raise ImproperlyConfigured("SECRET_KEY must be a long random value when DEBUG is off, not a placeholder.")
    if payments_backend == "fake":
        raise ImproperlyConfigured("PAYMENTS_BACKEND=fake is not allowed when DEBUG is off.")
    if allow_demo_purchases:
        raise ImproperlyConfigured("ALLOW_DEMO_PURCHASES is only for local development and is not allowed when DEBUG is off.")
