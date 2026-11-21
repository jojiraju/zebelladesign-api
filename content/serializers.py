from rest_framework import serializers

from content.models import Banner, ContactMessage, NewsletterSubscriber, Testimonial
from core.serializers import CamelModelSerializer, EpochMsField
from uploads.refs import MediaRefField


class BannerSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    desktop_image = MediaRefField(max_length=500)
    mobile_image = MediaRefField(max_length=500)
    starts_at = EpochMsField(required=False, allow_null=True)
    ends_at = EpochMsField(required=False, allow_null=True)
    order = serializers.IntegerField(required=False, allow_null=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Banner
        fields = [
            "id", "heading", "description", "cta_label", "href", "desktop_image", "mobile_image", "status",
            "starts_at", "ends_at", "order", "created_at", "updated_at",
        ]

    def validate_order(self, value):
        return value or 0


class TestimonialSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Testimonial
        fields = ["id", "name", "location", "quote", "verified", "status", "created_at", "updated_at"]


class SubscriberSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    created_at = EpochMsField(read_only=True)

    class Meta:
        model = NewsletterSubscriber
        fields = ["id", "email", "source", "created_at"]


class ContactMessageSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    created_at = EpochMsField(read_only=True)

    class Meta:
        model = ContactMessage
        fields = ["id", "name", "email", "topic", "message", "created_at"]
