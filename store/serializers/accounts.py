import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from accounts.models import User
from store.models import CustomerProfile
from store.validation import clean_address

USERNAME = re.compile(r"^[a-z0-9._]{3,30}$")
MAX_ADDRESSES = 10
MAX_WISHLIST = 200


def normalize_username(value: str) -> str:
    return (value or "").strip().lower()


def profile_of(user) -> CustomerProfile:
    return CustomerProfile.objects.get_or_create(user=user, defaults={"display_name": user.name})[0]


def profile_payload(user) -> dict:
    p = profile_of(user)
    return {
        "displayName": p.display_name or user.name,
        "email": user.email,
        "phone": p.phone,
        "addresses": p.addresses,
        "wishlist": p.wishlist,
    }


def user_payload(user) -> dict:
    p = profile_of(user)
    return {"id": str(user.pk), "username": user.username or "", "email": user.email, "phone": p.phone, "displayName": p.display_name or user.name}


def session_payload(user, token: str | None = None) -> dict:
    body = {"user": user_payload(user), "profile": profile_payload(user)}
    if token:
        body = {"token": token, **body}
    return body


class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    username = serializers.CharField(max_length=60, trim_whitespace=False)
    email = serializers.CharField(max_length=254)
    password = serializers.CharField(trim_whitespace=False, max_length=200)

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise ValidationError("Please enter your name.")
        return value

    def validate_username(self, value):
        value = normalize_username(value)
        if not USERNAME.match(value):
            raise ValidationError("Use 3-30 letters, numbers, dots or underscores.")
        if User.objects.filter(username=value).exists():
            raise ValidationError("This username is taken.")
        return value

    def validate_email(self, value):
        value = User.objects.normalize_email(value)
        try:
            validate_email(value)
        except DjangoValidationError as exc:
            raise ValidationError("Enter a valid email address.") from exc
        if User.objects.filter(email=value).exists():
            raise ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        candidate = User(email=attrs["email"], name=attrs["name"], username=attrs["username"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=254)
    password = serializers.CharField(trim_whitespace=False, max_length=200)


def clean_profile_patch(data) -> dict:
    """Only the profile's own keys, validated. Unknown keys are ignored."""
    if not isinstance(data, dict):
        raise ValidationError("Send the profile as an object.")
    out = {}
    if "displayName" in data:
        name = data["displayName"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
            raise ValidationError({"displayName": ["Please enter your name."]})
        out["display_name"] = name.strip()
    if "phone" in data:
        phone = data["phone"]
        if phone in (None, ""):
            out["phone"] = ""
        elif not isinstance(phone, str) or not re.match(r"^(\+91)?[6-9]\d{9}$", phone.strip()):
            raise ValidationError({"phone": ["Enter a valid 10-digit mobile number"]})
        else:
            out["phone"] = phone.strip()
    if "addresses" in data:
        items = data["addresses"]
        if not isinstance(items, list) or len(items) > MAX_ADDRESSES:
            raise ValidationError({"addresses": [f"You can save up to {MAX_ADDRESSES} addresses."]})
        out["addresses"] = [clean_address(a, keep_id=True) for a in items]
    if "wishlist" in data:
        ids = data["wishlist"]
        if not isinstance(ids, list) or len(ids) > MAX_WISHLIST or not all(isinstance(i, str) and 0 < len(i) <= 64 for i in ids):
            raise ValidationError({"wishlist": [f"Your wishlist can hold up to {MAX_WISHLIST} items."]})
        out["wishlist"] = list(dict.fromkeys(ids))
    return out
