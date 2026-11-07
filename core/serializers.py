import re
from collections.abc import Mapping
from datetime import datetime, timezone

from rest_framework import serializers


def to_camel(name: str) -> str:
    return re.sub(r"_([a-z0-9])", lambda m: m.group(1).upper(), name)


def to_snake(name: str) -> str:
    return re.sub(r"[A-Z]", lambda m: "_" + m.group(0).lower(), name)


class CamelMixin:
    """Converts top-level field names only, so keys inside JSON values are left as they are."""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        return {to_camel(k): v for k, v in data.items()}

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            data = {to_snake(k): v for k, v in data.items()}
        return super().to_internal_value(data)


class CamelSerializer(CamelMixin, serializers.Serializer):
    pass


class CamelModelSerializer(CamelMixin, serializers.ModelSerializer):
    pass


class EpochMsField(serializers.Field):
    default_error_messages = {"invalid": "Enter a valid time."}

    def to_representation(self, value):
        return round(value.timestamp() * 1000)

    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, (int, float)):
            self.fail("invalid")
        try:
            return datetime.fromtimestamp(data / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            self.fail("invalid")
