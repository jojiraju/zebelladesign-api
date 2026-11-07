from django.core.exceptions import ImproperlyConfigured


def validate_runtime(*, debug: bool, secret_key: str, payments_backend: str) -> None:
    """Refuse to start with settings that are only safe for local development."""
    if payments_backend not in {"razorpay", "fake"}:
        raise ImproperlyConfigured("PAYMENTS_BACKEND must be razorpay or fake.")
    if debug:
        return
    if len(secret_key) < 32 or secret_key.startswith("generate-"):
        raise ImproperlyConfigured("SECRET_KEY must be a long random value when DEBUG is off, not a placeholder.")
    if payments_backend == "fake":
        raise ImproperlyConfigured("PAYMENTS_BACKEND=fake is not allowed when DEBUG is off.")
