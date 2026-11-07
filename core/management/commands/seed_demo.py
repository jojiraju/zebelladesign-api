import secrets
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.seed.build import STAFF, build, clear_demo, copy_assets


class Command(BaseCommand):
    help = "Load sample data for local work and demos. Replaces earlier sample data."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Password for the three staff accounts. Generated when left out.")
        parser.add_argument("--force", action="store_true", help="Run even when DEBUG is off.")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("This loads fake data and DEBUG is off. Pass --force if that is really what you want.")
        password = opts["password"]
        generated = not password
        if generated:
            password = secrets.token_urlsafe(14)
        with transaction.atomic():
            clear_demo()
            build(password)
        copy_assets()
        if generated:
            path = Path(settings.BASE_DIR) / ".seed-credentials"
            path.write_text("".join(f"{email}: {password}\n" for email, *_ in STAFF), encoding="utf-8")
            self.stdout.write(f"Generated a staff password and saved it in {path.name}.")
        self.stdout.write(self.style.SUCCESS("Sample data loaded. Staff: " + ", ".join(email for email, *_ in STAFF)))
