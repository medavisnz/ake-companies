from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Role(models.TextChoices):
    ADMINISTRATOR = "administrator", "Administrator"
    COMPANY_SECRETARIAL = "company_secretarial", "Company secretarial"
    CLIENT_MANAGER = "client_manager", "Client manager"
    APPROVER = "approver", "Approver"
    AML_OFFICER = "aml_officer", "AML compliance officer"
    READ_ONLY = "read_only", "Read-only"


class User(AbstractUser):
    """A person who can sign in. Users are never deleted, only made inactive."""

    # True only for the seeded development users. The development sign-in page
    # will only ever sign in a user with this flag.
    is_dev_user = models.BooleanField(default=False)

    class Meta:
        ordering = ["first_name", "last_name", "username"]

    def __str__(self):
        return self.get_full_name() or self.email or self.username

    def audit_label(self):
        return str(self)

    def active_roles(self):
        """The set of role codes this person holds now. Cached per request."""
        if not hasattr(self, "_active_roles"):
            self._active_roles = frozenset(
                self.role_assignments.filter(ended_at__isnull=True).values_list("role", flat=True)
            )
        return self._active_roles

    def clear_role_cache(self):
        self.__dict__.pop("_active_roles", None)


class RoleAssignment(models.Model):
    """One role held by one person. A person can hold several roles.

    Removing a role ends the assignment (date and reason); the row stays.
    """

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="role_assignments")
    role = models.CharField(max_length=40, choices=Role.choices)
    granted_at = models.DateTimeField(default=timezone.now)
    granted_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    end_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["user", "role", "granted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                condition=Q(ended_at__isnull=True),
                name="one_active_assignment_per_user_and_role",
            )
        ]

    def __str__(self):
        return f"{self.user} – {self.get_role_display()}"

    def audit_label(self):
        return str(self)
