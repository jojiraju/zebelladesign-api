from django.contrib.auth.models import update_last_login
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import User
from store.auth import bearer_token, end_session, issue_session
from store.models import CustomerProfile
from store.serializers.accounts import (
    LoginSerializer,
    RegisterSerializer,
    clean_profile_patch,
    normalize_username,
    profile_of,
    profile_payload,
    session_payload,
)
from store.views.base import CustomerView, StoreView

WRONG_LOGIN = "Incorrect username or password."


class Throttled(StoreView):
    throttle_classes = [ScopedRateThrottle]


class RegisterView(Throttled):
    throttle_scope = "store_register"

    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        try:
            with transaction.atomic():
                user = User.objects.create_user(email=d["email"], password=d["password"], name=d["name"], username=d["username"])
                CustomerProfile.objects.create(user=user, display_name=d["name"])
        except IntegrityError as exc:  # Two sign-ups racing for the same name or email.
            raise ValidationError({"username": ["This username or email is already registered."]}) from exc
        token = issue_session(user)
        return Response({**session_payload(user, token), "isNewUser": True}, status=status.HTTP_201_CREATED)


def find_customer(identifier: str):
    identifier = (identifier or "").strip()
    if "@" in identifier:
        return User.objects.filter(email=User.objects.normalize_email(identifier)).first()
    return User.objects.filter(username=normalize_username(identifier)).first()


class LoginView(Throttled):
    throttle_scope = "store_login"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = find_customer(s.validated_data["username"])
        if user is None or not user.is_active or not user.check_password(s.validated_data["password"]):
            raise AuthenticationFailed(WRONG_LOGIN)
        if user.role is not None:
            raise PermissionDenied("Use a customer account to shop.")
        update_last_login(None, user)
        return Response(session_payload(user, issue_session(user)))


class MeView(CustomerView):
    def get(self, request):
        return Response(session_payload(request.user))


class LogoutView(StoreView):
    def post(self, request):
        token = bearer_token(request)
        if token:
            end_session(token)
        return Response({"ok": True})


class ResendVerificationView(StoreView):
    def post(self, request):
        return Response({"ok": True})


class ProfileView(CustomerView):
    def patch(self, request):
        changes = clean_profile_patch(request.data)
        profile = profile_of(request.user)
        for field, value in changes.items():
            setattr(profile, field, value)
        if changes:
            profile.save(update_fields=list(changes))
        return Response(profile_payload(request.user))
