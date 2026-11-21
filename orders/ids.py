import secrets

# No 0/O, 1/I: order ids get read out over the phone.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_order_id() -> str:
    from orders.models import Order

    while True:
        candidate = "ZB-" + "".join(secrets.choice(ALPHABET) for _ in range(8))
        if not Order.objects.filter(pk=candidate).exists():
            return candidate
