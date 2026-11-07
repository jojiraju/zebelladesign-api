from uploads.refs import doc_to_paths, doc_to_urls, images_to_api, images_to_db, to_path, to_url

BASE = "https://api.example.com/media/"


def test_to_url_and_to_path(settings):
    settings.MEDIA_URL = BASE
    assert to_url("products/a.webp") == BASE + "products/a.webp"
    assert to_path(BASE + "products/a.webp") == "products/a.webp"


def test_saving_twice_keeps_one_prefix(settings):
    settings.MEDIA_URL = BASE
    once = to_url(to_path(to_url("a/b.webp")))
    assert to_url(once) == once == BASE + "a/b.webp"
    assert to_path(to_path(once)) == "a/b.webp"


def test_external_urls_unchanged(settings):
    settings.MEDIA_URL = BASE
    ext = "https://cdn.other.com/x.jpg"
    assert to_url(ext) == ext
    assert to_path(ext) == ext


def test_empty_stays_empty():
    assert to_url("") == ""
    assert to_path("") == ""


def test_doc_conversion_is_nested_and_limited_to_image_keys(settings):
    settings.MEDIA_URL = BASE
    doc = {
        "hero": {"imageUrl": BASE + "content/h.webp", "mobileImageUrl": "", "ctaHref": BASE + "kept.webp"},
        "featuredCollections": [{"imageUrl": BASE + "content/t.webp", "href": "/shop"}],
        "social": [{"imageUrl": "https://ig.example/x.jpg", "href": BASE + "kept2"}],
        "editorialMessage": BASE + "text.webp",
    }
    stored = doc_to_paths(doc)
    assert stored["hero"]["imageUrl"] == "content/h.webp"
    assert stored["hero"]["mobileImageUrl"] == ""
    assert stored["hero"]["ctaHref"] == BASE + "kept.webp"
    assert stored["featuredCollections"][0]["imageUrl"] == "content/t.webp"
    assert stored["social"][0]["imageUrl"] == "https://ig.example/x.jpg"
    assert stored["editorialMessage"] == BASE + "text.webp"
    assert doc_to_urls(stored) == doc


def test_doc_conversion_does_not_mutate_input(settings):
    settings.MEDIA_URL = BASE
    doc = {"hero": {"imageUrl": BASE + "a.webp"}}
    doc_to_paths(doc)
    assert doc["hero"]["imageUrl"] == BASE + "a.webp"


def test_product_images_round_trip(settings):
    settings.MEDIA_URL = BASE
    sent = [{"url": BASE + "products/p/a.webp", "path": "products/p/a.webp", "alt": "front"}, {"url": BASE + "products/p/b.webp"}]
    stored = images_to_db(sent)
    assert stored == [{"path": "products/p/a.webp", "alt": "front"}, {"path": "products/p/b.webp", "alt": ""}]
    assert images_to_api(stored)[0] == {"url": BASE + "products/p/a.webp", "path": "products/p/a.webp", "alt": "front"}
    assert images_to_db(images_to_api(stored)) == stored
