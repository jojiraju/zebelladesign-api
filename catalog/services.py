from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify
from rest_framework.exceptions import NotFound, ValidationError

from audit.service import record
from catalog.models import InventoryMovement, Product, Variant

_VARIANT_FIELDS = ("sku", "size", "color", "color_hex")


def _unique_slug(data: dict, name: str, exclude_pk=None) -> str:
    slug = (data.get("slug") or "").strip() or slugify(name)
    if not slug:
        raise ValidationError("Enter a URL slug.")
    clash = Product.objects.filter(slug=slug)
    if exclude_pk:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise ValidationError(f'Another product already uses the URL "{slug}".')
    return slug


def _unique_sku(sku: str, exclude_pk=None) -> str:
    """SKUs identify one product each (archived ones included), ignoring case and spaces."""
    sku = (sku or "").strip()
    clash = Product.objects.filter(sku__iexact=sku)
    if exclude_pk:
        clash = clash.exclude(pk=exclude_pk)
    if sku and clash.exists():
        raise ValidationError(f"Another product already uses the SKU {sku.upper()}. Give this one its own code.")
    return sku


@transaction.atomic
def create_product(actor, data: dict) -> Product:
    data = dict(data)
    variants = data.pop("variants", [])
    collection_ids = data.pop("collection_ids", [])
    data["slug"] = _unique_slug(data, data["name"])
    data["sku"] = _unique_sku(data.get("sku", ""))
    product = Product.objects.create(**data)
    product.collections.set(collection_ids)
    for position, v in enumerate(variants):
        stock = v.get("stock", 0)
        Variant.objects.create(
            product=product, key=v["key"], stock=stock, reserved=0, position=position,
            **{f: v.get(f, "") or "" for f in _VARIANT_FIELDS},
        )
        if stock > 0:
            InventoryMovement.objects.create(
                product_id=str(product.pk), variant_key=v["key"], delta=stock, reason="initial stock", actor=actor.email
            )
    record(actor, "product.create", str(product.pk), {"name": product.name})
    return product


def _sync_variants(product: Product, variants: list[dict]) -> None:
    """Applies descriptive changes only. stock and reserved stay as they are in the database."""
    existing = {v.key: v for v in product.variants.select_for_update()}
    incoming = {v["key"] for v in variants}
    for key, variant in existing.items():
        if key not in incoming:
            if variant.reserved > 0:
                raise ValidationError(f'Variant "{key}" is held by open checkouts, so it can\'t be removed.')
            variant.delete()
    for position, v in enumerate(variants):
        values = {f: v.get(f, "") or "" for f in _VARIANT_FIELDS}
        current = existing.get(v["key"])
        if current is None:
            Variant.objects.create(product=product, key=v["key"], stock=0, reserved=0, position=position, **values)
        else:
            for field, value in values.items():
                setattr(current, field, value)
            current.position = position
            current.save(update_fields=[*_VARIANT_FIELDS, "position"])


@transaction.atomic
def update_product(actor, product: Product, data: dict) -> Product:
    data = dict(data)
    only_status = set(data) == {"status"}
    variants = data.pop("variants", None)
    collection_ids = data.pop("collection_ids", None)
    if "slug" in data or "name" in data:
        data["slug"] = _unique_slug({"slug": data.get("slug", product.slug)}, data.get("name", product.name), product.pk)
    if "sku" in data:
        data["sku"] = _unique_sku(data["sku"], product.pk)
    for field, value in data.items():
        setattr(product, field, value)
    product.save()
    if collection_ids is not None:
        product.collections.set(collection_ids)
    if variants is not None:
        _sync_variants(product, variants)
    if only_status:
        record(actor, "product.status", str(product.pk), {"next": product.status})
    else:
        record(actor, "product.update", str(product.pk), {"name": product.name})
    return Product.objects.prefetch_related("variants", "collections").get(pk=product.pk)


class DeleteRefused(Exception):
    """The product can't be deleted; the message says why."""


@transaction.atomic
def delete_product(actor, product: Product) -> None:
    """Permanently delete an archived product that no order has ever included.

    Anything ever ordered stays (archived) so past orders, invoices and reports keep their product.
    """
    from orders.models import OrderItem

    product = Product.objects.select_for_update().get(pk=product.pk)
    if product.status != Product.Status.ARCHIVED:
        raise DeleteRefused("Archive this product first, then you can delete it permanently.")
    if OrderItem.objects.filter(Q(product=product) | Q(product_ref=str(product.pk))).exists():
        raise DeleteRefused("This product is in a customer order, so it can't be deleted. It stays archived instead.")
    pk, name = str(product.pk), product.name
    product.delete()
    record(actor, "product.delete", pk, {"name": name})


@transaction.atomic
def adjust_stock(actor, product_id: str, variant_key: str, delta: int, reason: str, order_id: str | None = None, audit: bool = True) -> Variant:
    """Changes on-hand stock with the variant row locked. The result can't fall below what is held."""
    try:
        variant = Variant.objects.select_for_update().get(product_id=product_id, key=variant_key)
    except (Variant.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise NotFound("Product variant not found.") from exc
    if variant.stock + delta < variant.reserved:
        raise ValidationError(f"That would leave less stock than the {variant.reserved} held by open checkouts.")
    variant.stock += delta
    variant.save(update_fields=["stock"])
    InventoryMovement.objects.create(
        product_id=str(product_id), variant_key=variant_key, delta=delta, reason=reason, order_id=order_id, actor=actor.email
    )
    if audit:
        record(actor, "inventory.adjust", str(product_id), {"variantId": variant_key, "delta": delta})
    return variant
