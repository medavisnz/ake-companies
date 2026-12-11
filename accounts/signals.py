from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import Role
from .services import grant_role


@receiver(user_logged_in)
def make_first_administrator(sender, request, user, **kwargs):
    """The person named in FIRST_ADMIN_EMAIL becomes an Administrator on sign-in."""
    first_admin = settings.FIRST_ADMIN_EMAIL
    if not first_admin or (user.email or "").strip().lower() != first_admin:
        return
    if Role.ADMINISTRATOR in user.active_roles():
        return
    grant_role(
        user,
        Role.ADMINISTRATOR,
        actor=None,
        reason="Named as the first Administrator in configuration (FIRST_ADMIN_EMAIL).",
    )
