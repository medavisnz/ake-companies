from django.db import transaction
from django.utils import timezone

from audit.services import record

from .models import Role, RoleAssignment


@transaction.atomic
def grant_role(user, role, actor, reason=""):
    """Give a person a role and write it to the audit log."""
    assignment, created = RoleAssignment.objects.get_or_create(
        user=user, role=role, ended_at__isnull=True, defaults={"granted_by": actor}
    )
    if created:
        record(
            actor=actor,
            action="role_granted",
            obj=user,
            before={},
            after={"Role": Role(role).label},
            reason=reason,
        )
    user.clear_role_cache()
    return assignment


@transaction.atomic
def end_role(assignment, actor, reason):
    """Take a role away. The assignment is ended, never deleted."""
    if assignment.ended_at:
        return assignment
    assignment.ended_at = timezone.now()
    assignment.ended_by = actor
    assignment.end_reason = reason
    assignment.save()
    record(
        actor=actor,
        action="role_ended",
        obj=assignment.user,
        before={"Role": assignment.get_role_display()},
        after={},
        reason=reason,
    )
    assignment.user.clear_role_cache()
    return assignment


@transaction.atomic
def set_user_active(user, active, actor, reason):
    if user.is_active == active:
        return user
    user.is_active = active
    user.save(update_fields=["is_active"])
    record(
        actor=actor,
        action="update",
        obj=user,
        before={"Can sign in": "No" if active else "Yes"},
        after={"Can sign in": "Yes" if active else "No"},
        reason=reason,
    )
    return user
