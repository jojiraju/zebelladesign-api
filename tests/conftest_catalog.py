from catalog.models import Category, Collection


def category(slug="dresses"):
    return Category.objects.get_or_create(slug=slug, defaults={"name": slug.title()})[0]


def collection(slug="festive"):
    return Collection.objects.get_or_create(slug=slug, defaults={"name": slug.title()})[0]


def product_body(**over):
    body = {
        "name": "Rose Gown",
        "slug": "",
        "sku": "ZB-1",
        "description": "<p>Lovely</p>",
        "categoryId": category().pk,
        "collectionIds": [],
        "images": [],
        "price": 250000,
        "salePrice": None,
        "lowStockThreshold": 2,
        "status": "draft",
        "featured": False,
        "newArrival": False,
        "bestSeller": False,
        "seo": {},
        "variants": [{"id": "m", "sku": "ZB-1-M", "size": "M", "stock": 5, "reserved": 0}],
    }
    body.update(over)
    return body
