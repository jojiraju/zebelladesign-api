def dedupe_subscribers(model) -> None:
    """Lower-cases subscriber emails and drops later duplicates, keeping the oldest sign-up."""
    seen = set()
    for row in model.objects.order_by("created_at", "id"):
        email = row.email.strip().lower()
        if email in seen:
            row.delete()
            continue
        seen.add(email)
        if row.email != email:
            model.objects.filter(pk=row.pk).update(email=email)
