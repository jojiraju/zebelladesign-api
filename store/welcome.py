"""Welcome email for a new customer account."""
from django.conf import settings

from accounts.models import User
from orders import email_html as design
from store import emails


def send_welcome(user_id) -> None:
    user = User.objects.get(pk=user_id)
    first = (user.name or "").split()[0] if (user.name or "").strip() else ""
    hello = f"Hi {first}," if first else "Hi,"
    lines = [
        "Thank you for creating your Zebella Designs account.",
        "You can now save favourites to your wishlist, check out faster with saved addresses, and follow your orders from your account.",
    ]
    emails.send(
        user.email,
        "Welcome to Zebella Designs",
        f"{hello}\n\n" + "\n\n".join(lines) + f"\n\nStart shopping: {settings.SITE_URL}\n\nZebella Designs",
        design.simple(
            preheader="Your Zebella Designs account is ready.",
            heading="Welcome to Zebella Designs",
            paragraphs=[hello, *lines],
            button=("Start shopping", settings.SITE_URL),
        ),
    )
