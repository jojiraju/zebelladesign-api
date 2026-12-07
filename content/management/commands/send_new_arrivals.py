from django.core.management.base import BaseCommand

from content.new_arrivals import send_round


class Command(BaseCommand):
    help = "Send this week's new-arrivals email to subscribers who haven't had it (run daily)."

    def handle(self, *args, **options):
        self.stdout.write(f"new-arrivals emails sent: {send_round()}")
