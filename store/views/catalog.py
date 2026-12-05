import uuid

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from catalog.models import Category, Collection, Product
from content.models import Advertisement, Banner, ContentDocument, Testimonial
from store.serializers.catalog import public_advertisement, public_banner, public_category, public_collection, public_product, public_testimonial
from store.views.base import StoreView
from uploads.refs import doc_to_urls

MAX_BY_IDS = 100


def published_products():
    return Product.objects.filter(status=Product.Status.PUBLISHED).select_related("category").prefetch_related("variants", "collections")


class ProductsView(StoreView):
    def get(self, request):
        return Response([public_product(p) for p in published_products()])


class ProductsByIdsView(StoreView):
    def get(self, request):
        raw = [i.strip() for i in request.query_params.get("ids", "").split(",") if i.strip()]
        if len(raw) > MAX_BY_IDS:
            raise ValidationError(f"Ask for at most {MAX_BY_IDS} products at a time.")
        ids = []
        for value in raw:
            try:
                ids.append(uuid.UUID(value))
            except ValueError:
                continue  # Unknown ids simply aren't returned.
        products = published_products().filter(pk__in=ids) if ids else []
        return Response({"products": [public_product(p) for p in products]})


class CategoriesView(StoreView):
    def get(self, request):
        return Response([public_category(c) for c in Category.objects.filter(visible=True).order_by("order", "name")])


class CollectionsView(StoreView):
    def get(self, request):
        return Response([public_collection(c) for c in Collection.objects.filter(visible=True).order_by("order", "name")])


class DocumentView(StoreView):
    key = ""

    def get(self, request):
        doc = ContentDocument.objects.filter(pk=self.key).first()
        return Response(doc_to_urls(doc.data) if doc else {})


class BannersView(StoreView):
    def get(self, request):
        return Response([public_banner(b) for b in Banner.objects.filter(status="published")])


class AdvertisementsView(StoreView):
    """Homepage advertisement carousel: published, inside their dates (checked here, not left to the site), in CMS order."""

    def get(self, request):
        now = timezone.now()
        ads = Advertisement.objects.filter(status="published").filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now), Q(ends_at__isnull=True) | Q(ends_at__gt=now),
        ).exclude(desktop_image="", mobile_image="")
        return Response([public_advertisement(a) for a in ads])


class TestimonialsView(StoreView):
    def get(self, request):
        return Response([public_testimonial(t) for t in Testimonial.objects.filter(status="published")])
