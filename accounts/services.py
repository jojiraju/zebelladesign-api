from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.models import User
from audit.service import record


@transaction.atomic
def set_role(actor: User, target: User, role: str | None) -> User:
    if role is not None and role not in User.Role.values:
        raise ValidationError({"role": ["Choose admin, editor, fulfillment or no role."]})
    if actor.pk == target.pk:
        raise ValidationError("You can't change your own role.")
    # Lock the admin rows so two admins removing each other at the same time can't leave none.
    admins = list(User.objects.select_for_update().filter(role=User.Role.ADMIN).values_list("pk", flat=True))
    if target.pk in admins and role != User.Role.ADMIN and len(admins) <= 1:
        raise ValidationError("This is the last administrator, so their role can't be removed.")
    target.role = role
    target.save(update_fields=["role"])
    if role is not None:
        from store.auth import end_sessions

        end_sessions(target)  # Store tokens must never belong to a staff account.
    record(actor, "user.role", str(target.pk), {"role": role})
    return target
