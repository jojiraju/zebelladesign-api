from django.db import transaction

from store.models import Cart


@transaction.atomic
def remove_lines(user, items: list[dict]) -> None:
    """Takes bought quantities out of the saved cart; anything added since stays (website consumeCheckout)."""
    cart = Cart.objects.select_for_update().filter(user=user).first()
    if cart is None:
        return
    bought: dict[tuple, int] = {}
    for i in items:
        key = (i["productId"], i["variantId"])
        bought[key] = bought.get(key, 0) + i["quantity"]
    kept = []
    for line in cart.items:
        left = line["quantity"] - bought.pop((line["productId"], line["variantId"]), 0)
        if left > 0:
            kept.append({**line, "quantity": left})
    cart.items = kept
    cart.save(update_fields=["items", "updated_at"])
