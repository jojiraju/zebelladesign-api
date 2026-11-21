"""Field rules copied from zebelladesign-web src/lib/validation.ts (addressSchema)."""
import re
import uuid

from rest_framework.exceptions import ValidationError

PHONE = re.compile(r"^(\+91)?[6-9]\d{9}$")
PINCODE = re.compile(r"^\d{6}$")

_TEXT_RULES = {  # field: (min, max, required)
    "fullName": (2, 100, True),
    "line1": (3, 200, True),
    "line2": (0, 200, False),
    "city": (2, 80, True),
    "state": (2, 80, True),
}


def clean_address(raw, *, keep_id: bool = False) -> dict:
    """Returns a cleaned address or raises ValidationError keyed by field."""
    if not isinstance(raw, dict):
        raise ValidationError({"address": ["Enter a complete address."]})
    errors: dict[str, list[str]] = {}
    out: dict[str, str] = {}

    def text(name):
        value = raw.get(name)
        return value.strip() if isinstance(value, str) else ("" if value is None else None)

    for name, (lo, hi, required) in _TEXT_RULES.items():
        value = text(name)
        if value is None or (required and len(value) < lo) or len(value) > hi:
            errors[name] = ["Please check this field."]
        elif value:
            out[name] = value
    phone = text("phone")
    if not phone or not PHONE.match(phone):
        errors["phone"] = ["Enter a valid 10-digit mobile number"]
    else:
        out["phone"] = phone
    pincode = text("pincode")
    if not pincode or not PINCODE.match(pincode):
        errors["pincode"] = ["Enter a 6-digit PIN code"]
    else:
        out["pincode"] = pincode
    country = text("country")
    out["country"] = country or "India"
    if keep_id:
        ident = raw.get("id")
        out["id"] = ident.strip()[:64] if isinstance(ident, str) and ident.strip() else uuid.uuid4().hex
        label = raw.get("label")
        if isinstance(label, str) and label.strip():
            out["label"] = label.strip()[:40]
    if errors:
        raise ValidationError(errors)
    return out
