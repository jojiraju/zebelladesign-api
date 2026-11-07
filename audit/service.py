from audit.models import AuditLog


def record(actor, action: str, target: str, detail: dict | None = None) -> None:
    """Add an audit entry. Call inside the change's transaction so a rollback removes it too."""
    AuditLog.objects.create(
        actor=str(actor.pk), actor_email=actor.email, action=action, target=str(target), detail=detail
    )
