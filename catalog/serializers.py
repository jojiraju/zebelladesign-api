from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from catalog import services
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product, Variant
from core.serializers import CamelModelSerializer, CamelSerializer, EpochMsField
from uploads.refs import MediaRefField, images_to_api, images_to_db


class TaxonomySerializer(CamelModelSerializer):
    id = serializers.CharField(source="pk", read_only=True)
    slug = serializers.SlugField(max_length=120)
    image_url = MediaRefField(max_length=500)
    order = serializers.IntegerField(required=False, allow_null=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    def validate_order(self, value):
        return value or 0

    def validate_slug(self, value):
        model = self.Meta.model
        if self.instance is None:
            if model.objects.filter(pk=value).exists():
                raise ValidationError(f'"{value}" already exists.')
        elif value != self.instance.pk:
            raise ValidationError("The URL slug can't change after creation.")
        return value

    class Meta:
        fields = [
            "id", "name", "slug", "description", "image_url", "order", "visible", "seo_title", "seo_description",
            "created_at", "updated_at",
        ]


class CategorySerializer(TaxonomySerializer):
    class Meta(TaxonomySerializer.Meta):
        model = Category


class CollectionSerializer(TaxonomySerializer):
    class Meta(TaxonomySerializer.Meta):
        model = Collection
        fields = [*TaxonomySerializer.Meta.fields, "featured"]


class CouponSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    code = serializers.CharField(max_length=60)
    starts_at = EpochMsField(required=False, allow_null=True)
    ends_at = EpochMsField(required=False, allow_null=True)
    product_ids = serializers.ListField(child=serializers.CharField(), required=False)
    collection_ids = serializers.ListField(child=serializers.CharField(), required=False)
    used_count = serializers.IntegerField(read_only=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Coupon
        fields = [
            "id", "code", "type", "value", "min_order", "max_discount", "starts_at", "ends_at", "usage_limit",
            "per_user_limit", "product_ids", "collection_ids", "active", "used_count", "created_at", "updated_at",
        ]

    def validate_code(self, value):
        code = value.strip().upper()
        clash = Coupon.objects.filter(code=code)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError(f'"{code}" already exists.')
        return code

    def validate(self, attrs):
        kind = attrs.get("type", getattr(self.instance, "type", None))
        value = attrs.get("value", getattr(self.instance, "value", None))
        if kind == "percent" and not (value is not None and 0 < value <= 100):
            raise ValidationError("Percentage must be between 1 and 100.")
        if kind == "fixed" and not (value is not None and value > 0):
            raise ValidationError("Enter a fixed discount above zero.")
        return attrs


class VariantSerializer(CamelModelSerializer):
    id = serializers.CharField(source="key", max_length=120)
    sku = serializers.CharField(required=False, allow_blank=True, max_length=120)
    size = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=60)
    color = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=60)
    color_hex = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=9)
    stock = serializers.IntegerField(required=False, min_value=0)
    reserved = serializers.IntegerField(read_only=True)

    class Meta:
        model = Variant
        fields = ["id", "sku", "size", "color", "color_hex", "stock", "reserved"]


class ImagesField(serializers.Field):
    default_error_messages = {"invalid": "Images must be a list of uploaded files."}

    def to_representation(self, value):
        return images_to_api(value or [])

    def to_internal_value(self, data):
        if not isinstance(data, list) or not all(isinstance(i, dict) and (i.get("url") or i.get("path")) for i in data):
            self.fail("invalid")
        return images_to_db(data)


class ProductSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    name = serializers.CharField(required=False, allow_blank=True, max_length=300)
    slug = serializers.CharField(required=False, allow_blank=True, max_length=200)
    sku = serializers.CharField(required=False, allow_blank=True, max_length=100)
    category_id = serializers.CharField(required=False, allow_blank=True)
    category_slug = serializers.CharField(read_only=True)
    collection_ids = serializers.ListField(child=serializers.CharField(), required=False)
    images = ImagesField(required=False)
    video_url = MediaRefField(source="video_path", max_length=500, allow_null=False)
    price = serializers.IntegerField(required=False, min_value=0)
    variants = VariantSerializer(many=True, required=False)
    sold_count = serializers.IntegerField(read_only=True)
    is_demo = serializers.BooleanField(read_only=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Product
        fields = [
            "id", "name", "slug", "sku", "description", "fabric", "care", "size_guide", "category_id", "category_slug",
            "collection_ids", "images", "video_url", "price", "sale_price", "variants", "low_stock_threshold", "status",
            "featured", "new_arrival", "best_seller", "sold_count", "seo", "is_demo", "created_at", "updated_at",
        ]

    def validate(self, attrs):
        def current(field, default=None):
            return attrs[field] if field in attrs else getattr(self.instance, field, default)

        if not (current("name") or "").strip():
            raise ValidationError("Name is required.")
        if not (current("sku") or "").strip():
            raise ValidationError("SKU is required.")
        if not Category.objects.filter(pk=current("category_id") or "").exists():
            raise ValidationError("Choose a category.")
        price = current("price") or 0
        if price <= 0:
            raise ValidationError("Enter a price above zero.")
        sale = current("sale_price")
        if sale is not None and sale >= price:
            raise ValidationError("Sale price must be lower than the regular price (or leave it empty).")
        if self.instance is None or "variants" in attrs:
            variants = attrs.get("variants") or []
            if not variants:
                raise ValidationError("Add at least one size/colour variant.")
            keys = [v["key"] for v in variants]
            if len(set(keys)) != len(keys):
                raise ValidationError("Two variants have the same size and colour.")
        images = current("images") or []
        if current("status") == Product.Status.PUBLISHED and not images:
            raise ValidationError("Add at least one image before publishing.")
        ids = attrs.get("collection_ids") or []
        if Collection.objects.filter(pk__in=ids).count() != len(set(ids)):
            raise ValidationError("One of the chosen collections no longer exists.")
        return attrs

    def create(self, validated_data):
        return services.create_product(self.context["request"].user, validated_data)

    def update(self, instance, validated_data):
        return services.update_product(self.context["request"].user, instance, validated_data)


class AdjustSerializer(CamelSerializer):
    product_id = serializers.CharField()
    variant_id = serializers.CharField()
    delta = serializers.IntegerField()
    reason = serializers.CharField(max_length=300)

    def validate_delta(self, value):
        if isinstance(self.initial_data.get("delta"), (bool, float)):
            raise ValidationError("Enter a whole number.")
        if value == 0:
            raise ValidationError("Enter a non-zero change.")
        return value

    def validate_reason(self, value):
        if len(value.strip()) < 2:
            raise ValidationError("Please give a reason.")
        return value.strip()


class MovementSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    variant_id = serializers.CharField(source="variant_key")
    created_at = EpochMsField(read_only=True)

    class Meta:
        model = InventoryMovement
        fields = ["id", "product_id", "variant_id", "delta", "reason", "order_id", "actor", "created_at"]
