import uuid

from django.db import models
from django.utils import timezone


class Timestamped(models.Model):
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TaxonomyBase(Timestamped):
    slug = models.SlugField(primary_key=True, max_length=120)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    image_url = models.CharField(max_length=500, blank=True)
    order = models.IntegerField(default=0)
    visible = models.BooleanField(default=True)
    seo_title = models.CharField(max_length=300, blank=True)
    seo_description = models.TextField(blank=True)

    class Meta:
        abstract = True
        ordering = ["order", "name"]


class Category(TaxonomyBase):
    pass


class Collection(TaxonomyBase):
    featured = models.BooleanField(default=False)


class Coupon(Timestamped):
    class Type(models.TextChoices):
        PERCENT = "percent"
        FIXED = "fixed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=60, unique=True)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.PERCENT)
    # Percent for percent coupons, paise for fixed ones.
    value = models.FloatField()
    min_order = models.PositiveIntegerField(null=True, blank=True)
    max_discount = models.PositiveIntegerField(null=True, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_user_limit = models.PositiveIntegerField(null=True, blank=True)
    product_ids = models.JSONField(default=list, blank=True)
    collection_ids = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)
    used_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


class Product(Timestamped):
    class Status(models.TextChoices):
        DRAFT = "draft"
        PUBLISHED = "published"
        ARCHIVED = "archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=300)
    slug = models.SlugField(max_length=200, unique=True)
    sku = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    fabric = models.TextField(blank=True)
    care = models.TextField(blank=True)
    size_guide = models.TextField(blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    collections = models.ManyToManyField(Collection, blank=True, related_name="products")
    images = models.JSONField(default=list, blank=True)
    video_path = models.CharField(max_length=500, blank=True)
    price = models.PositiveIntegerField()
    sale_price = models.PositiveIntegerField(null=True, blank=True)
    low_stock_threshold = models.PositiveIntegerField(default=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    featured = models.BooleanField(default=False)
    new_arrival = models.BooleanField(default=False)
    best_seller = models.BooleanField(default=False)
    sold_count = models.PositiveIntegerField(default=0)
    seo = models.JSONField(default=dict, blank=True)
    is_demo = models.BooleanField(default=False)
    # When the product first went on sale; the weekly new-arrivals email uses it.
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)

    @property
    def collection_ids(self):
        return [c.pk for c in self.collections.all()]

    @property
    def category_slug(self):
        return self.category_id


class Variant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    key = models.CharField(max_length=120)
    sku = models.CharField(max_length=120, blank=True)
    size = models.CharField(max_length=60, blank=True)
    color = models.CharField(max_length=60, blank=True)
    color_hex = models.CharField(max_length=9, blank=True)
    stock = models.IntegerField(default=0)
    reserved = models.IntegerField(default=0)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["product", "key"], name="unique_variant_key_per_product")]


class InventoryMovement(models.Model):
    # Plain values rather than foreign keys, so stock history survives deletions.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product_id = models.CharField(max_length=64, db_index=True)
    variant_key = models.CharField(max_length=120)
    delta = models.IntegerField()
    reason = models.CharField(max_length=300)
    order_id = models.CharField(max_length=64, null=True, blank=True)
    actor = models.CharField(max_length=254, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
