"""Writing to the audit log.

Views never save a record directly. They call `save_new`, `save_changes` or
`end_record`, which save the record and write the audit entry in the same
database transaction, so one can't happen without the other.
"""

import datetime
from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from .models import AuditLog

SYSTEM_LABEL = "System"
# "entity" is left out because every entry already records its company.
# "approved_details_fingerprint" is an internal check value, not something a person reads.
SKIP_FIELDS = {"id", "created_at", "updated_at", "entity", "approved_details_fingerprint"}


def _display(obj, field):
    value = getattr(obj, field.name)
    if value is None or value == "":
        return ""
    if field.choices:
        return str(getattr(obj, f"get_{field.name}_display")())
    if isinstance(field, models.ForeignKey):
        return str(value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, datetime.datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, datetime.date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def restricted_fields(obj):
    return tuple(getattr(obj, "RESTRICTED_FIELDS", ()))


def snapshot(obj):
    """The record's values as plain text, keyed by field label. Restricted fields are left out."""
    restricted = set(restricted_fields(obj))
    data = {}
    for field in obj._meta.concrete_fields:
        if field.name in SKIP_FIELDS or field.name in restricted:
            continue
        data[_label(field)] = _display(obj, field)
    return data


def _label(field):
    label = str(field.verbose_name)
    return label[:1].upper() + label[1:]


def _entity_of(obj):
    getter = getattr(obj, "audit_entity", None)
    return getter() if getter else None


def record(actor, action, obj, before, after, reason="", restricted=(), entity=None):
    """Write one audit entry. `before` and `after` must not hold restricted information."""
    entry = AuditLog.objects.create(
        actor=actor,
        actor_label=str(actor) if actor else SYSTEM_LABEL,
        action=action,
        entity=entity or _entity_of(obj),
        object_type=obj._meta.model_name,
        object_id=obj.pk,
        object_label=str(obj.audit_label() if hasattr(obj, "audit_label") else obj)[:300],
        before=before,
        after=after,
        restricted_fields_changed=list(restricted),
        reason=reason,
    )
    # An approval to file lapses if the company's details change afterwards.
    from registry.filings import after_audited_change

    after_audited_change(entry, obj)
    return entry


def _restricted_labels(obj, names):
    return [_label(obj._meta.get_field(name)) for name in names]


@transaction.atomic
def save_new(actor, obj, reason="", extra=None):
    """Save a new record and write a "created" entry."""
    obj.save()
    set_fields = [name for name in restricted_fields(obj) if getattr(obj, name) not in (None, "")]
    for name in set_fields:
        obj.record_restricted_change(name, None, getattr(obj, name), actor)
    after = {k: v for k, v in snapshot(obj).items() if v != ""}
    after.update(extra or {})
    record(actor, "create", obj, {}, after, reason, _restricted_labels(obj, set_fields))
    return obj


@transaction.atomic
def save_changes(actor, obj, reason="", action="update", extra_before=None, extra_after=None):
    """Save changes to an existing record and write an entry with the before and after values.

    Returns the audit entry, or None if nothing actually changed.
    """
    old = type(obj).objects.select_for_update().get(pk=obj.pk)
    old_values, new_values = snapshot(old), snapshot(obj)
    before = {k: v for k, v in old_values.items() if new_values.get(k) != v}
    after = {k: new_values[k] for k in before}
    before.update(extra_before or {})
    after.update(extra_after or {})
    changed_restricted = [
        name for name in restricted_fields(obj) if getattr(old, name) != getattr(obj, name)
    ]
    if not before and not after and not changed_restricted:
        return None
    obj.save()
    for name in changed_restricted:
        obj.record_restricted_change(name, getattr(old, name), getattr(obj, name), actor)
    return record(
        actor, action, obj, before, after, reason, _restricted_labels(obj, changed_restricted)
    )


def end_record(actor, obj, reason, action="end"):
    """End or archive a record (date and reason already set on it). Nothing is deleted."""
    return save_changes(actor, obj, reason=reason, action=action)
