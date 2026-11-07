import logging

from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.exceptions import ValidationError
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


def api_exception_handler(exc, context):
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
