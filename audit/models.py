from django.conf import settings
from django.db import models
from django.utils import timezone

ACTIONS = [
    ("create", "Created"),
    ("update", "Changed"),
    ("end", "Ended"),
    ("archive", "Archived"),
    ("role_granted", "Role given"),
    ("role_ended", "Role removed"),
    ("register_accepted", "Register value accepted"),
    ("client_confirmed", "Client confirmation recorded"),
    ("approved", "Approved"),
    ("approval_lapsed", "Approval lapsed"),
    ("filing_requested", "Filing requested"),
    ("filing_failed", "Filing failed"),
    ("lodged", "Lodged"),
    ("cancelled", "Cancelled"),
]


class AuditLog(models.Model):
    """Who did what, when, with the values before and after.

    Append-only. The application has no screen or code path that changes or
    removes an entry, and the database itself refuses UPDATE and DELETE on
    this table (see registry/migrations/0002_database_guards.py).

    Restricted personal information is never written here. When a restricted
    field changes, only its name is recorded in `restricted_fields_changed`.
    """

    at = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    actor_label = models.CharField(max_length=200)
    action = models.CharField(max_length=20, choices=ACTIONS)
    entity = models.ForeignKey(
        "registry.Entity",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    object_type = models.CharField(max_length=60, db_index=True)
    object_id = models.BigIntegerField(null=True, blank=True)
    object_label = models.CharField(max_length=300)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    restricted_fields_changed = models.JSONField(default=list)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self):
        return f"{self.at:%d/%m/%Y %H:%M} {self.actor_label} {self.action} {self.object_label}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("Audit log entries can't be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Audit log entries can't be removed.")

    def changes(self):
        """Rows for display: (field, before, after)."""
        keys = list(self.before.keys()) + [k for k in self.after if k not in self.before]
        rows = [(key, self.before.get(key, ""), self.after.get(key, "")) for key in keys]
        rows += [
            (name, "(not shown)", "(changed, not shown)") for name in self.restricted_fields_changed
        ]
        return rows
