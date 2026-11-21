from django.core.management.base import BaseCommand
from django.utils import timezone

from orders.models import Order
from store.checkout import expire_if_due


class Command(BaseCommand):
    help = "Cancel unpaid storefront orders whose payment hold has run out, returning their stock. Run every few minutes."

    def handle(self, *args, **opts):
        due = Order.objects.filter(fulfillment_status="awaiting_payment", hold_expires_at__lte=timezone.now())
        released = sum(1 for o in due if expire_if_due(o).fulfillment_status == "cancelled")
        self.stdout.write(f"Released {released} expired holds.")
