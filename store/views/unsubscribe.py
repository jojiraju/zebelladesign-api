from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from content import new_arrivals
from orders import email_html as design


@csrf_exempt  # mail apps send one-click unsubscribes as a bare POST (RFC 8058)
@require_http_methods(["GET", "POST"])
def unsubscribe(request):
    """Link at the bottom of newsletter emails. The signed token is the only proof needed."""
    if not new_arrivals.unsubscribe(request.GET.get("token") or request.POST.get("token") or ""):
        return HttpResponse(design.simple(
            preheader="", heading="This link doesn't work",
            paragraphs=["The unsubscribe link is broken or incomplete. Please use the link from the latest email."],
        ), status=400)
    return HttpResponse(design.simple(
        preheader="", heading="You've been unsubscribed",
        paragraphs=["You won't get the new arrivals email from Zebella Designs any more. You can subscribe again on our website at any time."],
        button=("Visit the shop", f"{settings.SITE_URL}/shop"),
    ))
