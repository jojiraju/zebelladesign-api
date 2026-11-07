"""The database stores media paths. The API speaks full URLs. These helpers convert between them."""
from django.conf import settings
from rest_framework import serializers

MEDIA_KEYS = {"imageUrl", "mobileImageUrl", "desktopImage", "mobileImage"}
_EXTERNAL = ("http://", "https://", "//", "data:", "/")


def to_path(value: str) -> str:
    if value and value.startswith(settings.MEDIA_URL):
        return value[len(settings.MEDIA_URL):]
    return value


def to_url(value: str) -> str:
    if not value or value.startswith(_EXTERNAL):
        return value
    return settings.MEDIA_URL + value


def _convert(data, fn):
    if isinstance(data, dict):
        out = {}
        for key, value in data.items():
            if key in MEDIA_KEYS and isinstance(value, str):
                out[key] = fn(value)
            else:
                out[key] = _convert(value, fn)
        return out
    if isinstance(data, list):
        return [_convert(item, fn) for item in data]
    return data


def doc_to_paths(data):
    return _convert(data, to_path)


def doc_to_urls(data):
    return _convert(data, to_url)


def images_to_db(items: list[dict]) -> list[dict]:
    """Product gallery images, as sent by the panel, in stored form."""
    return [{"path": to_path(i.get("path") or i.get("url") or ""), "alt": i.get("alt") or ""} for i in items]


def images_to_api(items: list[dict]) -> list[dict]:
    return [{"url": to_url(i["path"]), "path": i["path"], "alt": i.get("alt", "")} for i in items]


class MediaRefField(serializers.CharField):
    """A single image or video: a path in the database and a full URL in JSON."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        super().__init__(**kwargs)

    def to_representation(self, value):
        return to_url(str(value))

    def to_internal_value(self, data):
        return to_path(super().to_internal_value(data))
