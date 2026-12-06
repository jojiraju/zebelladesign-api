from django.core.management.base import BaseCommand

from catalog.models import Category, Collection
from content.management.commands.load_policies import fill_default_policies
from content.models import ContentDocument

BRAND = "Zebella Designs"

CATEGORIES = [
    ("anarkalis", "Anarkalis", "Floor-sweeping flares with fitted bodices and fine trims."),
    ("frocks", "Frocks", "Playful, twirl-ready frocks for festive days and evenings."),
    ("salwar-sets", "Salwar Sets", "Comfortable kurta, salwar and dupatta sets for every day."),
    ("cord-sets", "Cord Sets", "Coordinated tops and bottoms, easy to wear and easy to style."),
    ("gowns", "Gowns", "Statement gowns for weddings, receptions and celebrations."),
]

COLLECTIONS = [
    ("christmas-collection", "Christmas Collection", "Reds, greens and gold: festive silhouettes for the holiday season.", True),
    ("top-bottom-sets", "Top & Bottom Sets", "Matching sets that are effortless to wear and easy to gift.", True),
    ("frocks", "Frocks", "Twirl-worthy frocks in joyful colours and soft fabrics.", False),
    ("salwar-sets", "Salwar Sets", "Classic kurta and salwar sets with modern details.", False),
    ("festive-wear", "Festive Wear", "Embroidered, trimmed and made for celebrations.", False),
    ("signature-collection", "Signature Collection", "Our most-loved designs, refined season after season.", True),
]


class Command(BaseCommand):
    help = "Add the categories, collections, delivery settings and starter policies a new store needs. Existing ones are left as they are."

    def handle(self, *args, **opts):
        added = 0
        for order, (slug, name, description) in enumerate(CATEGORIES):
            _, created = Category.objects.get_or_create(slug=slug, defaults={
                "name": name, "description": description, "order": order,
                "seo_title": f"{name} | {BRAND}", "seo_description": description,
            })
            added += created
        for order, (slug, name, description, featured) in enumerate(COLLECTIONS):
            _, created = Collection.objects.get_or_create(slug=slug, defaults={
                "name": name, "description": description, "order": order, "featured": featured,
                "seo_title": f"{name} | {BRAND}", "seo_description": description,
            })
            added += created
        self.stdout.write(self.style.SUCCESS(f"Added {added} categories and collections."))
        self._shipping_defaults()
        fill_default_policies()

    def _shipping_defaults(self):
        """Delivery charges and GST rate the website's checkout needs. Values already set in the CMS are kept."""
        doc, _ = ContentDocument.objects.get_or_create(pk="store_settings", defaults={"data": {}})
        data = dict(doc.data)
        data.setdefault("shippingMethods", [{"id": "standard", "label": "Standard Delivery", "fee": 9900, "freeAbove": 299900, "eta": "5–8 business days"}])
        data.setdefault("taxInclusiveRatePercent", 5)
        if data != doc.data:
            doc.data = data
            doc.save(update_fields=["data", "updated_at"])
