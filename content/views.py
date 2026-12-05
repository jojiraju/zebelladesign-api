from django.db import transaction
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm
from audit.service import record
from content.models import Advertisement, Banner, ContactMessage, ContentDocument, NewsletterSubscriber, Testimonial
from content.serializers import AdvertisementSerializer, BannerSerializer, ContactMessageSerializer, SubscriberSerializer, TestimonialSerializer
from core.pagination import capped
from core.viewsets import AuditedModelViewSet
from uploads.refs import doc_to_paths, doc_to_urls


class BannerViewSet(AuditedModelViewSet):
    audit_name = "banners"
    read_permission = write_permission = HasPerm("content:write")
    queryset = Banner.objects.all()
    serializer_class = BannerSerializer
    pagination_class = capped(1000)


class AdvertisementViewSet(AuditedModelViewSet):
    audit_name = "advertisements"
    read_permission = write_permission = HasPerm("content:write")
    queryset = Advertisement.objects.all()
    serializer_class = AdvertisementSerializer
    pagination_class = capped(1000)


class TestimonialViewSet(AuditedModelViewSet):
    audit_name = "testimonials"
    read_permission = write_permission = HasPerm("content:write")
    queryset = Testimonial.objects.all()
    serializer_class = TestimonialSerializer
    pagination_class = capped(1000)


class DocumentView(APIView):
    """A whole-document read and write. The audit names match what the panel has always logged."""

    permission_classes = [HasPerm("content:write")]
    key = ""
    audit_action = ""
    audit_target = ""

    def get(self, request):
        doc = ContentDocument.objects.filter(pk=self.key).first()
        return Response(doc_to_urls(doc.data) if doc else {})

    def put(self, request):
        if not isinstance(request.data, dict):
            raise ValidationError("Expected a JSON object.")
        with transaction.atomic():
            doc, _ = ContentDocument.objects.update_or_create(pk=self.key, defaults={"data": doc_to_paths(request.data)})
            record(request.user, self.audit_action, self.audit_target)
        return Response(doc_to_urls(doc.data))


class NewsletterList(generics.ListAPIView):
    permission_classes = [HasPerm("roles:manage")]
    serializer_class = SubscriberSerializer
    pagination_class = capped(1000)
    queryset = NewsletterSubscriber.objects.all()


class ContactMessageList(generics.ListAPIView):
    permission_classes = [HasPerm("content:write")]
    serializer_class = ContactMessageSerializer
    pagination_class = capped(1000)
    queryset = ContactMessage.objects.all()
