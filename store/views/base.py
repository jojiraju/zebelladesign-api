from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from store.auth import OptionalStoreTokenAuthentication, StoreTokenAuthentication


class StoreView(APIView):
    """Public storefront endpoint: no admin authentication is attempted."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Bearer"  # Keeps failed sign-ins as 401.


class OptionalCustomerView(StoreView):
    """Public, but knows the customer when a valid store token is sent."""

    authentication_classes = [OptionalStoreTokenAuthentication]


class CustomerView(StoreView):
    authentication_classes = [StoreTokenAuthentication]
    permission_classes = [IsAuthenticated]


class StoreNotFound(StoreView):
    def _missing(self, request, *args, **kwargs):
        raise NotFound("Not found.")

    get = post = put = patch = delete = _missing
