import json
from pathlib import Path

from django.core.management.base import BaseCommand

from content.models import ContentDocument

DEFAULTS_FILE = Path(__file__).resolve().parents[2] / "default_policies.json"


def fill_default_policies() -> list[str]:
    """Put the starter text into any policy (shipping, returns, privacy, terms) that is empty in the store settings.
    Policies already written in the CMS are left alone. Returns the keys that were filled."""
    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    doc, _ = ContentDocument.objects.get_or_create(pk="store_settings", defaults={"data": {}})
    data = dict(doc.data) if isinstance(doc.data, dict) else {}
    policies = dict(data.get("policies") or {})
    filled = [k for k in defaults if not str(policies.get(k) or "").strip()]
    if filled:
        policies.update({k: defaults[k] for k in filled})
        data["policies"] = policies
        doc.data = data
        doc.save(update_fields=["data", "updated_at"])
    return filled


class Command(BaseCommand):
    help = "Fill empty store policies (shipping, returns, privacy, terms) with the starter text, ready to edit in the CMS. Written policies are kept."

    def handle(self, *args, **opts):
        filled = fill_default_policies()
        self.stdout.write(self.style.SUCCESS(f"Filled: {', '.join(filled)}." if filled else "All policies already have text; nothing changed."))
