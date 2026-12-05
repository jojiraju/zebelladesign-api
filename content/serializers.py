from rest_framework import serializers

from content.models import Advertisement, Banner, ContactMessage, NewsletterSubscriber, Testimonial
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


class AdvertisementSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    desktop_image = MediaRefField(max_length=500, required=False, allow_blank=True)
    mobile_image = MediaRefField(max_length=500, required=False, allow_blank=True)
    starts_at = EpochMsField(required=False, allow_null=True)
    ends_at = EpochMsField(required=False, allow_null=True)
    order = serializers.IntegerField(required=False, allow_null=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Advertisement
        fields = [
            "id", "title", "desktop_image", "mobile_image", "href", "status", "starts_at", "ends_at", "order", "created_at", "updated_at",
        ]

    def validate_order(self, value):
        return value or 0

    def validate(self, attrs):
        # A published advertisement needs a picture to show.
        status = attrs.get("status", getattr(self.instance, "status", "draft"))
        desktop = attrs.get("desktop_image", getattr(self.instance, "desktop_image", ""))
        mobile = attrs.get("mobile_image", getattr(self.instance, "mobile_image", ""))
        if status == "published" and not (desktop or mobile):
            raise serializers.ValidationError({"desktopImage": "Upload a desktop or mobile image before publishing."})
        starts, ends = attrs.get("starts_at", getattr(self.instance, "starts_at", None)), attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if starts and ends and ends <= starts:
            raise serializers.ValidationError({"endsAt": "The end must be after the start."})
        return attrs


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
