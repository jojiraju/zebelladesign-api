from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView


class StoreView(APIView):
    """Public storefront endpoint: no admin authentication is attempted."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Bearer"  # Keeps failed sign-ins as 401.


class StoreNotFound(StoreView):
    def _missing(self, request, *args, **kwargs):
        raise NotFound("Not found.")

    get = post = put = patch = delete = _missing
