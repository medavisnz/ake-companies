"""Microsoft Entra ID sign-in (OpenID Connect). Only loaded when ENTRA_ENABLED is on."""

from mozilla_django_oidc.auth import OIDCAuthenticationBackend

from audit.services import record

from .models import User


def _email(claims):
    return (claims.get("email") or claims.get("preferred_username") or "").strip().lower()


class EntraBackend(OIDCAuthenticationBackend):
    """Matches the Microsoft 365 account to a user by email address.

    A new person is created with no role, so they see nothing until an
    Administrator gives them one.
    """

    def verify_claims(self, claims):
        return bool(_email(claims))

    def filter_users_by_claims(self, claims):
        email = _email(claims)
        if not email:
            return User.objects.none()
        return User.objects.filter(email__iexact=email)

    def create_user(self, claims):
        email = _email(claims)
        user = User(
            username=email,
            email=email,
            first_name=claims.get("given_name", "")[:150],
            last_name=claims.get("family_name", "")[:150],
        )
        user.set_unusable_password()
        user.save()
        record(
            actor=None,
            action="create",
            obj=user,
            before={},
            after={"Email": email},
            reason="First sign-in with Microsoft 365.",
        )
        return user

    def update_user(self, user, claims):
        return user
