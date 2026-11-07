from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Create the first administrator, or promote an existing user to administrator."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--password", help="Asked for interactively when left out.")

    def handle(self, *args, **opts):
        email = User.objects.normalize_email(opts["email"])
        user = User.objects.filter(email=email).first()
        password = opts["password"]
        if password is None:
            password = getpass("Password: ")
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        if user is None:
            user = User.objects.create_user(email=email, password=password, name=opts["name"], role="admin", verified=True)
        else:
            user.role = "admin"
            user.set_password(password)
            if opts["name"]:
                user.name = opts["name"]
            user.save()
        self.stdout.write(self.style.SUCCESS(f"{user.email} is now an administrator."))
