"""Public shapes from zebelladesign-web src/lib/types.ts and src/lib/content.ts."""
from catalog.models import Product
from catalog.serializers import CategorySerializer, CollectionSerializer, ProductSerializer
from content.serializers import AdvertisementSerializer, BannerSerializer, TestimonialSerializer

PRODUCT_KEYS = [
    "id", "slug", "name", "sku", "description", "fabric", "care", "categoryId", "categorySlug", "collectionIds", "images",
    "videoUrl", "price", "salePrice", "variants", "lowStockThreshold", "status", "featured", "newArrival", "bestSeller",
    "soldCount", "sizeGuide", "seo", "isDemo", "createdAt", "updatedAt",
]


def public_product(p: Product) -> dict:
    data = ProductSerializer(p).data
    out = {key: data.get(key) for key in PRODUCT_KEYS}
    # Shoppers see what can be bought; how much is held for other checkouts is not theirs to know.
    out["variants"] = [
        {
            **v,
            # Missing options are null, not "": the website matches choices with `v.color ?? undefined`.
            **{k: v.get(k) or None for k in ("size", "color", "colorHex")},
            "stock": max(0, v["stock"] - v["reserved"]),
            "reserved": 0,
        }
        for v in data["variants"]
    ]
    out["seo"] = out["seo"] or {}
    return out


def _taxonomy(data: dict) -> dict:
    out = {k: v for k, v in data.items() if k not in ("seoTitle", "seoDescription", "createdAt", "updatedAt")}
    out["seo"] = {"title": data.get("seoTitle", ""), "description": data.get("seoDescription", "")}
    return out


def public_category(c) -> dict:
    return _taxonomy(CategorySerializer(c).data)


def public_collection(c) -> dict:
    return _taxonomy(CollectionSerializer(c).data)


def public_banner(b) -> dict:
    return dict(BannerSerializer(b).data)


def public_advertisement(a) -> dict:
    return dict(AdvertisementSerializer(a).data)


def public_testimonial(t) -> dict:
    return dict(TestimonialSerializer(t).data)
