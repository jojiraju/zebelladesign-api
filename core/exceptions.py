import logging

from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from core.serializers import to_camel

logger = logging.getLogger(__name__)


def _first_error(errors) -> str:
    """The first leaf message, prefixed with a readable field name."""
    if isinstance(errors, dict):
        for field, value in errors.items():
            if not value:
                continue
            text = _first_error(value)
            # Items in a list are keyed by position, which means nothing to the person reading this.
            if isinstance(field, int) or field in ("non_field_errors", "detail"):
                return text
            return f"{field.replace('_', ' ').capitalize()}: {text}"
        return "Invalid request."
    if isinstance(errors, (list, tuple)):
        for item in errors:
            if item:
                return _first_error(item)
        return "Invalid request."
    return str(errors)


def is_store_request(request) -> bool:
    return bool(request) and request.path.startswith("/api/store/")


def _first_code(exc) -> str:
    codes = exc.get_codes() if hasattr(exc, "get_codes") else getattr(exc, "default_code", "error")
    while isinstance(codes, (dict, list)):
        if isinstance(codes, dict):
            codes = next(iter(codes.values()), "error")
        else:
            codes = codes[0] if codes else "error"
    return str(codes)


def _first_message(errors) -> str:
    if isinstance(errors, dict):
        return next((_first_message(v) for v in errors.values() if v), "Invalid request.")
    if isinstance(errors, (list, tuple)):
        return next((_first_message(v) for v in errors if v), "Invalid request.")
    return str(errors)


def _field_messages(detail: dict) -> dict:
    return {to_camel(str(k)): _first_message(v) for k, v in detail.items()}


def _to_store_body(exc, response) -> dict:
    """The storefront reads { error, code } (see zebelladesign-web src/lib/api/client.ts)."""
    if response.status_code >= 500 and not isinstance(exc, APIException):  # A crash: never show its details.
        return {"error": "Something went wrong on our side. Please try again.", "code": "server_error"}
    message = response.data.get("message") if isinstance(response.data, dict) else None
    if isinstance(exc, ValidationError):
        message = _first_message(exc.detail)  # Shoppers read this: no field-name prefix.
    body = {"error": message or "Something went wrong. Please try again.", "code": _first_code(exc)}
    if isinstance(exc, ValidationError) and isinstance(exc.detail, dict):
        body["fields"] = _field_messages(exc.detail)
    return body


def api_exception_handler(exc, context):
    response = _admin_exception_handler(exc, context)
    if is_store_request(context.get("request")):
        response.data = _to_store_body(exc, response)
    return response


def _admin_exception_handler(exc, context):
    if isinstance(exc, ProtectedError):
        return Response(
            {"message": "This is still in use, so it can't be deleted."}, status=status.HTTP_409_CONFLICT
        )

    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled API error", exc_info=exc)
        return Response(
            {"message": "Something went wrong on the server. Please try again."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, ValidationError):
        body = {"message": _first_error(exc.detail)}
        if isinstance(exc.detail, dict):
            body["errors"] = {to_camel(k): v for k, v in exc.detail.items()}
        response.data = body
    elif isinstance(response.data, dict) and "detail" in response.data:
        response.data = {"message": str(response.data["detail"])}
    return response
