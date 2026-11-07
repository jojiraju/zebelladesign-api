from datetime import datetime, timezone

import pytest
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from core.pagination import capped
from core.serializers import CamelSerializer, EpochMsField


class Sample(CamelSerializer):
    seo_title = serializers.CharField()
    meta_data = serializers.JSONField(required=False)
    starts_at = EpochMsField(required=False, allow_null=True)


def test_camel_top_level_only_on_output():
    out = Sample({"seo_title": "t", "meta_data": {"some_key": 1}}).data
    assert out["seoTitle"] == "t"
    assert out["metaData"] == {"some_key": 1}


def test_camel_input_maps_to_snake():
    s = Sample(data={"seoTitle": "t", "metaData": {"someKey": 1}})
    assert s.is_valid(), s.errors
    assert s.validated_data["seo_title"] == "t"
    assert s.validated_data["meta_data"] == {"someKey": 1}


def test_epoch_ms_round_trip():
    s = Sample(data={"seoTitle": "t", "startsAt": 1762500000123})
    assert s.is_valid(), s.errors
    dt = s.validated_data["starts_at"]
    assert dt.tzinfo is not None
    assert EpochMsField().to_representation(dt) == 1762500000123


def test_epoch_ms_null():
    s = Sample(data={"seoTitle": "t", "startsAt": None})
    assert s.is_valid(), s.errors
    assert s.validated_data["starts_at"] is None
    assert Sample({"seo_title": "t", "starts_at": None}).data["startsAt"] is None


@pytest.mark.parametrize("bad", ["soon", True, {}])
def test_epoch_ms_rejects_non_numbers(bad):
    s = Sample(data={"seoTitle": "t", "startsAt": bad})
    assert not s.is_valid()


class Validating(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        s = Sample(data=request.data)
        s.is_valid(raise_exception=True)
        return Response({})


class Missing(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        raise NotFound("Order not found.")


class Exploding(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        raise RuntimeError("secret internals")


factory = APIRequestFactory()


def test_validation_error_shape():
    r = Validating.as_view()(factory.post("/", {}, format="json"))
    assert r.status_code == 400
    assert r.data["message"] == "Seo title: This field is required."
    assert r.data["errors"]["seoTitle"] == ["This field is required."]


def test_404_shape():
    r = Missing.as_view()(factory.get("/"))
    assert r.status_code == 404
    assert r.data["message"] == "Order not found."


def test_unexpected_error_hides_details():
    r = Exploding.as_view()(factory.get("/"))
    assert r.status_code == 500
    assert "secret" not in r.data["message"]
    assert r.data["message"]


def test_pagination_cap():
    pager = capped(50)()
    request = factory.get("/", {"limit": 999999})
    from rest_framework.request import Request

    page = pager.paginate_queryset(list(range(100)), Request(request))
    assert len(page) == 50
    resp = pager.get_paginated_response(page)
    assert resp.data["count"] == 100
    assert set(resp.data) == {"count", "results"}


def test_pagination_default_is_cap():
    from rest_framework.request import Request

    pager = capped(7)()
    assert len(pager.paginate_queryset(list(range(20)), Request(factory.get("/")))) == 7


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
