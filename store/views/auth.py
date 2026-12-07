from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import User
from orders import email_html as design
from store import emails
from store.auth import bearer_token, end_session, end_sessions, issue_session
from store.models import CustomerProfile
from store.welcome import send_welcome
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
                transaction.on_commit(lambda: send_welcome(user.pk))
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


BAD_RESET = "This reset link is invalid or has expired."


def reset_token(user) -> str:
    return f"{urlsafe_base64_encode(force_bytes(user.pk))}.{default_token_generator.make_token(user)}"


def user_from_reset_token(token) -> User | None:
    if not isinstance(token, str) or token.count(".") != 1:
        return None
    uid, check = token.split(".")
    try:
        user = User.objects.filter(pk=urlsafe_base64_decode(uid).decode()).first()
    except (ValueError, TypeError, DjangoValidationError):
        return None
    if user is None or user.role is not None or not user.is_active or not default_token_generator.check_token(user, check):
        return None
    return user


class PasswordResetView(Throttled):
    throttle_scope = "store_reset"

    def post(self, request):
        identifier = request.data.get("identifier") if isinstance(request.data, dict) else None
        user = find_customer(identifier) if isinstance(identifier, str) and identifier.strip() else None
        if user is not None and user.is_active and user.role is None:
            link = f"{settings.SITE_URL}/reset-password?token={reset_token(user)}"
            hello = f"Hi {(user.name or '').split()[0] if (user.name or '').split() else 'there'},"
            emails.send(
                user.email,
                "Reset your Zebella Designs password",
                f"{hello}\n\n"
                f"Use this link to choose a new password. It works once and expires in 24 hours:\n{link}\n\n"
                "If you didn't ask for this, you can ignore this email.\n\nZebella Designs",
                html=design.simple(
                    preheader="Choose a new password for your Zebella Designs account.",
                    heading="Reset your password",
                    paragraphs=[
                        hello,
                        "We got a request to reset the password for your Zebella Designs account. "
                        "Tap the button to choose a new one. The link works once and expires in 24 hours.",
                        "If you didn't ask for this, you can ignore this email. Your password stays the same.",
                    ],
                    button=("Choose a new password", link),
                ),
            )
        return Response({"ok": True})


class PasswordResetConfirmView(Throttled):
    throttle_scope = "store_reset"

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        user = user_from_reset_token(data.get("token"))
        if user is None:
            raise ValidationError(BAD_RESET)
        password = data.get("password")
        if not isinstance(password, str) or not password:
            raise ValidationError({"password": ["Choose a new password."]})
        try:
            validate_password(password, user=user)
        except DjangoValidationError as exc:
            raise ValidationError({"password": list(exc.messages)}) from exc
        user.set_password(password)
        user.save(update_fields=["password"])
        end_sessions(user)
        return Response({"ok": True})
