from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from accounts.permissions import HasPerm
from accounts.serializers import CustomerSerializer, LoginSerializer, session_user
from accounts.services import set_role

USER_LIST_CAP = 2000


class PublicView(APIView):
    """Token endpoints ignore any Authorization header, so a stale one can't block them."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Bearer"  # Keeps failed logins as 401 even though no authenticator is configured here.


class LoginView(PublicView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        email = User.objects.normalize_email(s.validated_data["email"])
        user = authenticate(request, username=email, password=s.validated_data["password"])
        if user is None:
            raise AuthenticationFailed("Incorrect email or password.")
        update_last_login(None, user)
        refresh = RefreshToken.for_user(user)
        return Response({"token": str(refresh.access_token), "refresh": str(refresh), "user": session_user(user)})


class RefreshView(PublicView):
    def post(self, request):
        s = TokenRefreshSerializer(data=request.data)
        try:
            s.is_valid(raise_exception=True)
        except TokenError as exc:
            raise AuthenticationFailed("Your session has expired. Please sign in again.") from exc
        return Response({"token": s.validated_data["access"], "refresh": s.validated_data["refresh"]})


class LogoutView(PublicView):
    def post(self, request):
        try:
            RefreshToken(str(request.data.get("refresh", ""))).blacklist()
        except TokenError:
            pass  # Already expired or invalid: the session is over either way.
        return Response({"ok": True})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(session_user(request.user))


class UsersView(APIView):
    def get_permissions(self):
        perm = "customers:read" if self.request.method == "GET" else "roles:manage"
        return [HasPerm(perm)()]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        users = User.objects.order_by("-date_joined")
        if q:
            users = users.filter(Q(email__icontains=q) | Q(name__icontains=q))
        return Response({"users": CustomerSerializer(users[:USER_LIST_CAP], many=True).data})

    def post(self, request):
        try:
            target = User.objects.get(pk=request.data.get("uid"))
        except (User.DoesNotExist, DjangoValidationError, ValueError, TypeError) as exc:
            raise NotFound("User not found.") from exc
        set_role(request.user, target, request.data.get("role"))
        return Response({"ok": True})
