import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from audit.models import AuditLog
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product
from content.models import Advertisement, Banner, ContactMessage, ContentDocument, NewsletterSubscriber, Testimonial
from orders.models import Order
from reports.models import ProductEvent


class Command(BaseCommand):
    help = "Delete all store content and customers for a fresh start. Staff logins are kept. This cannot be undone."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Confirm that everything except staff logins should be deleted.")
        parser.add_argument("--force", action="store_true", help="Run even when DEBUG is off.")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("DEBUG is off, so this may be a live system. Pass --force if that is really what you want.")
        if settings.STORAGE_BACKEND != "local":
            raise CommandError("Files are on S3, which this command does not clear. Remove them there first.")
        if not opts["yes"]:
            raise CommandError("This deletes all content and customers and cannot be undone. Pass --yes to confirm.")

        with transaction.atomic():
            # Orders first, then products, then what products depend on.
            for model in (Order, Product, Category, Collection, Coupon, InventoryMovement, Banner, Advertisement, Testimonial, ContentDocument, NewsletterSubscriber, ContactMessage, ProductEvent, AuditLog):
                model.objects.all().delete()
            customers, _ = User.objects.filter(role__isnull=True).delete()

        media = Path(settings.MEDIA_ROOT)
        if media.is_dir():
            for entry in media.iterdir():
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()

        staff = User.objects.count()
        self.stdout.write(self.style.SUCCESS(f"All content deleted. {staff} staff logins kept."))
