from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response


def capped(max_limit_value: int) -> type[LimitOffsetPagination]:
    """Pagination class returning {count, results}, defaulting to and never exceeding the cap."""

    class CappedPagination(LimitOffsetPagination):
        default_limit = max_limit_value
        max_limit = max_limit_value

        def get_paginated_response(self, data):
            return Response({"count": self.count, "results": data})

    return CappedPagination
