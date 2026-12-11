"""Register snapshots: storing them and comparing them with Ake's own records.

n8n reads the Companies Register and posts a snapshot per company (see
docs/data-contract.md). This module:

* parses a snapshot tolerantly - unknown fields are kept in the raw JSON, and a
  missing or unreadable field is "not supplied", never "empty on the register";
* stores it once per (NZBN, time checked);
* compares the latest snapshot with Ake's record, section by section;
* opens an event when the register changes between two snapshots and Ake's
  records don't explain the change.
"""

import calendar
import datetime
import re
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from audit.services import save_changes, save_new

from .models import (
    Address,
    AnnualReturnMonthChange,
    Entity,
    Event,
    Filing,
    IgnoredRegisterCompany,
    RegisterSnapshot,
)

MONTH_NUMBERS = {calendar.month_name[i].lower(): i for i in range(1, 13)}
MONTH_NUMBERS.update({calendar.month_abbr[i].lower(): i for i in range(1, 13)})

# How the register words a status -> Ake's own status.
REGISTER_STATUSES = {
    "registered": Entity.Status.REGISTERED,
    "removed": Entity.Status.REMOVED,
    "in liquidation": Entity.Status.IN_LIQUIDATION,
    "in receivership": Entity.Status.IN_RECEIVERSHIP,
}


class SnapshotRejected(ValueError):
    """The snapshot can't be stored. The message names the problem, never the values."""


# --- reading a snapshot ---------------------------------------------------------


def _text(value):
    if not isinstance(value, str):
        raise ValueError
    return value.strip()


def _date(value):
    parsed = parse_date(_text(value))
    if parsed is None:
        raise ValueError
    return parsed


def _month(value):
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 12:
        return value
    return MONTH_NUMBERS[_text(value).lower()]


def _count(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError
    return value


# column on RegisterSnapshot -> how to read it from the JSON
PARSERS = {
    "company_number": _text,
    "legal_name": _text,
    "entity_status": _text,
    "registration_date": _date,
    "registered_address": _text,
    "annual_return_month": _month,
    "annual_return_last_filed": _date,
    "directors_count": _count,
    "shareholders_count": _count,
    "total_shares": _count,
    "companies_office_url": _text,
}


def parse(payload):
    """Returns the values for a RegisterSnapshot. Raises SnapshotRejected if it can't be stored."""
    if not isinstance(payload, dict):
        raise SnapshotRejected("The body must be one JSON object for one company.")
    nzbn = payload.get("nzbn")
    if not isinstance(nzbn, str) or not re.fullmatch(r"\d{13}", nzbn.strip()):
        raise SnapshotRejected("nzbn is required and must be 13 digits.")
    checked_raw = payload.get("checked_at")
    checked_at = parse_datetime(checked_raw) if isinstance(checked_raw, str) else None
    if checked_at is None:
        raise SnapshotRejected("checked_at is required and must be an ISO 8601 date and time.")
    if timezone.is_naive(checked_at):
        checked_at = checked_at.replace(tzinfo=datetime.UTC)
    values = {"nzbn": nzbn.strip(), "checked_at": checked_at, "raw": payload}
    supplied, not_understood = [], []
    for name, parser in PARSERS.items():
        raw = payload.get(name)
        # null or an empty string for a date or number means "not supplied".
        if raw is None or (raw == "" and parser not in (_text,)):
            continue
        try:
            values[name] = parser(raw)
        except (ValueError, KeyError):
            not_understood.append(name)
            continue
        supplied.append(name)
    values["supplied"] = supplied
    values["not_understood"] = not_understood
    return values


def ingest(payload):
    """Store one snapshot. Returns (snapshot, created). The same one posted twice is stored once."""
    values = parse(payload)
    existing = RegisterSnapshot.objects.filter(
        nzbn=values["nzbn"], checked_at=values["checked_at"]
    ).first()
    if existing:
        return existing, False
    entity = Entity.objects.filter(nzbn=values["nzbn"]).first()
    try:
        with transaction.atomic():
            snapshot = RegisterSnapshot.objects.create(entity=entity, **values)
            if entity:
                _after_new_snapshot(entity, snapshot)
    except IntegrityError:
        # Two identical posts arrived at the same moment.
        return (
            RegisterSnapshot.objects.get(nzbn=values["nzbn"], checked_at=values["checked_at"]),
            False,
        )
    return snapshot, True


# --- finding snapshots ----------------------------------------------------------


def snapshots_for(entity):
    if not entity.nzbn:
        return RegisterSnapshot.objects.none()
    return RegisterSnapshot.objects.filter(nzbn=entity.nzbn)


def latest_snapshot(entity):
    return snapshots_for(entity).order_by("-checked_at").first()


def unmatched_snapshots():
    """The latest snapshot for each NZBN that matches no company and hasn't been ignored."""
    known = set(Entity.objects.exclude(nzbn="").values_list("nzbn", flat=True))
    ignored = set(
        IgnoredRegisterCompany.objects.filter(ended_on__isnull=True).values_list("nzbn", flat=True)
    )
    latest = {}
    counts = {}
    for snapshot in RegisterSnapshot.objects.order_by("-checked_at"):
        if snapshot.nzbn in known or snapshot.nzbn in ignored:
            continue
        counts[snapshot.nzbn] = counts.get(snapshot.nzbn, 0) + 1
        latest.setdefault(snapshot.nzbn, snapshot)
    return [{"snapshot": s, "count": counts[s.nzbn]} for s in latest.values()]


# --- comparing ------------------------------------------------------------------

MATCH, MISMATCH, NOT_SUPPLIED, NOT_RECORDED, NOT_AVAILABLE = (
    "match",
    "mismatch",
    "not_supplied",
    "not_recorded",
    "not_available",
)
STATE_LABELS = {
    MATCH: "Passed",
    MISMATCH: "Mismatch",
    NOT_SUPPLIED: "Not supplied by the register check",
    NOT_RECORDED: "Nothing recorded by Ake to compare",
    NOT_AVAILABLE: "Not yet available",
}

PASSED, PARTLY, UNAVAILABLE = "passed", "partly", "not_available"
SECTION_LABELS = {
    PASSED: "Passed",
    MISMATCH: "Mismatch",
    PARTLY: "Partly checked",
    UNAVAILABLE: "Not yet available",
}


@dataclass
class Row:
    key: str
    label: str
    ours: str
    register: str
    state: str
    # The field on the company that "accept the register's value" would change, if allowed.
    accept_field: str = ""
    accept_value: object = None
    correction: object = None  # an open "register needs correcting" event, if any
    note: str = ""

    @property
    def state_label(self):
        return STATE_LABELS[self.state]


@dataclass
class Section:
    key: str
    title: str
    rows: list = field(default_factory=list)

    @property
    def status(self):
        states = {row.state for row in self.rows}
        if MISMATCH in states:
            return MISMATCH
        if MATCH not in states:
            return UNAVAILABLE
        return PASSED if states == {MATCH} else PARTLY

    @property
    def status_label(self):
        return SECTION_LABELS[self.status]

    @property
    def mismatches(self):
        return [row for row in self.rows if row.state == MISMATCH]


def _squash(text):
    """For comparing names and addresses: ignore case, punctuation and spacing."""
    return re.sub(r"[^\w]+", " ", str(text or "").casefold()).strip()


def _nzdate(value):
    return value.strftime("%d/%m/%Y") if value else ""


def _row(snapshot, key, label, ours, ours_text, source, same=None, register_text=None, **extra):
    """Compare one value. `source` is the snapshot column the register value comes from."""
    if source not in snapshot.supplied:
        return Row(key, label, ours_text, "", NOT_SUPPLIED)
    theirs = getattr(snapshot, source)
    matches = same(ours, theirs) if same else ours == theirs
    return Row(
        key,
        label,
        ours_text,
        str(theirs) if register_text is None else register_text(theirs),
        MATCH if matches else MISMATCH,
        **extra,
    )


def _last_lodged_return(entity):
    return entity.filings.filter(
        filing_type=Filing.FilingType.ANNUAL_RETURN, status=Filing.Status.LODGED
    ).aggregate(year=Max("period_year"))["year"]


def compare(entity, snapshot):
    """The five sections of the Passed/Mismatch view for one company and one snapshot."""
    today = timezone.localdate()
    status_code = REGISTER_STATUSES.get(snapshot.entity_status.strip().lower())
    month_name = (
        calendar.month_name[snapshot.annual_return_month] if snapshot.annual_return_month else ""
    )

    details = Section("details", "Company details")
    details.rows = [
        _row(
            snapshot,
            "name",
            "Name",
            entity.name,
            entity.name,
            "legal_name",
            same=lambda a, b: _squash(a) == _squash(b),
            accept_field="name",
            accept_value=snapshot.legal_name,
        ),
        _row(
            snapshot,
            "company_number",
            "Company number",
            entity.company_number,
            entity.company_number,
            "company_number",
            accept_field="company_number",
            accept_value=snapshot.company_number,
        ),
        _row(
            snapshot,
            "status",
            "Status",
            entity.status,
            entity.get_status_display(),
            "entity_status",
            same=lambda a, b: status_code == a,
            # A status Ake has no word for can't be accepted; it needs a person to look.
            accept_field="status" if status_code else "",
            accept_value=status_code,
        ),
        _row(
            snapshot,
            "incorporation_date",
            "Incorporated",
            entity.incorporation_date,
            _nzdate(entity.incorporation_date),
            "registration_date",
            register_text=_nzdate,
            accept_field="incorporation_date",
            accept_value=snapshot.registration_date,
        ),
    ]

    addresses = Section("addresses", "Addresses")
    current = [
        a
        for a in entity.addresses.all()
        if a.effective_from <= today and (a.effective_to is None or a.effective_to >= today)
    ]
    registered = [a for a in current if a.address_type == Address.AddressType.REGISTERED_OFFICE]
    ours_registered = registered[0].address if registered else ""
    addresses.rows = [
        _row(
            snapshot,
            "registered_office",
            "Registered office",
            ours_registered,
            ours_registered,
            "registered_address",
            same=lambda a, b: _squash(a) == _squash(b),
            note="To change Ake's record, end the old address and add the new one.",
        ),
        Row("address_for_service", "Address for service", "", "", NOT_AVAILABLE),
        Row("address_for_records", "Address for records", "", "", NOT_AVAILABLE),
    ]

    directors = Section("directors", "Directors")
    officer_count = sum(
        1
        for o in entity.officers.all()
        if o.appointed_on <= today and (o.ceased_on is None or o.ceased_on >= today)
    )
    directors.rows = [
        _row(
            snapshot,
            "directors_count",
            "Number of directors",
            officer_count,
            str(officer_count),
            "directors_count",
            note="Add or end the director in Ake's record, or say Ake's record is right.",
        ),
        Row("director_details", "Names and appointment dates", "", "", NOT_AVAILABLE),
    ]

    shares = Section("shareholdings", "Shareholdings")
    holdings = [h for h in entity.holdings.all() if h.end_date is None]
    total = sum(h.quantity() for h in holdings)
    shares.rows = [
        _row(
            snapshot,
            "shareholders_count",
            "Number of shareholdings",
            len(holdings),
            str(len(holdings)),
            "shareholders_count",
            note="Ake's record changes only through the holdings and the share ledger.",
        ),
        _row(
            snapshot,
            "total_shares",
            "Total shares on issue",
            total,
            str(total),
            "total_shares",
            note="Ake's record changes only through a share ledger entry.",
        ),
        Row("holding_details", "Holders and allocations", "", "", NOT_AVAILABLE),
    ]

    returns = Section("annual_return", "Annual return")
    returns.rows = [
        _row(
            snapshot,
            "annual_return_month",
            "Annual return month",
            entity.annual_return_month,
            entity.get_annual_return_month_display() or "",
            "annual_return_month",
            register_text=lambda _: month_name,
            accept_field="annual_return_month",
            accept_value=snapshot.annual_return_month,
        )
    ]
    last_year = _last_lodged_return(entity)
    if "annual_return_last_filed" not in snapshot.supplied:
        returns.rows.append(Row("last_return", "Last return filed", "", "", NOT_SUPPLIED))
    else:
        filed = snapshot.annual_return_last_filed
        if last_year is None:
            # Ake may simply not hold the history (for example before import).
            state, ours_text = NOT_RECORDED, "No lodged return recorded"
        else:
            state = MATCH if last_year == filed.year else MISMATCH
            ours_text = f"{last_year} return lodged"
        returns.rows.append(
            Row(
                "last_return",
                "Last return filed",
                ours_text,
                _nzdate(filed),
                state,
                note="Ake's record changes only by recording a lodged return.",
            )
        )

    sections = [details, addresses, directors, shares, returns]
    open_corrections = {
        e.field_key: e
        for e in entity.events.filter(
            event_type=Event.REGISTER_CORRECTION, status=Event.Status.OPEN
        )
    }
    for section in sections:
        for row in section.rows:
            row.correction = open_corrections.get(row.key)
    return sections


def find_row(sections, key):
    for section in sections:
        for row in section.rows:
            if row.key == key:
                return row
    return None


def overall(sections):
    statuses = {section.status for section in sections}
    if MISMATCH in statuses:
        return MISMATCH
    return PASSED if statuses & {PASSED, PARTLY} else UNAVAILABLE


def check(entity):
    """(latest snapshot, sections, overall status) for a company. All None if never checked."""
    snapshot = latest_snapshot(entity)
    if snapshot is None:
        return None, None, None
    sections = compare(entity, snapshot)
    return snapshot, sections, overall(sections)


def has_unresolved_mismatch(entity):
    return check(entity)[2] == MISMATCH


# --- changes between two snapshots ------------------------------------------------

# snapshot column -> (row in the comparison, plain name)
WATCHED = {
    "legal_name": ("name", "name"),
    "company_number": ("company_number", "company number"),
    "entity_status": ("status", "status"),
    "registration_date": ("incorporation_date", "incorporation date"),
    "registered_address": ("registered_office", "registered office address"),
    "annual_return_month": ("annual_return_month", "annual return month"),
    "annual_return_last_filed": ("last_return", "date the last annual return was filed"),
    "directors_count": ("directors_count", "number of directors"),
    "shareholders_count": ("shareholders_count", "number of shareholdings"),
    "total_shares": ("total_shares", "total shares on issue"),
}


def _shown(value):
    if isinstance(value, datetime.date):
        return _nzdate(value)
    return "(empty)" if value in ("", None) else str(value)


def _after_new_snapshot(entity, snapshot):
    """Open events for unexplained changes and close corrections the register has now made."""
    newer = snapshots_for(entity).filter(checked_at__gt=snapshot.checked_at).exists()
    if newer:
        return  # an older snapshot arriving late says nothing about the register today
    sections = compare(entity, snapshot)
    checked = timezone.localtime(snapshot.checked_at)

    previous = (
        snapshots_for(entity)
        .filter(checked_at__lt=snapshot.checked_at)
        .order_by("-checked_at")
        .first()
    )
    if previous:
        for column, (row_key, name) in WATCHED.items():
            if column not in snapshot.supplied or column not in previous.supplied:
                continue
            before, after = getattr(previous, column), getattr(snapshot, column)
            if before == after:
                continue
            row = find_row(sections, row_key)
            if row and row.state == MATCH:
                continue  # Ake's record already shows the new value, so the change is explained
            if column == "annual_return_month":
                before, after = calendar.month_name[before], calendar.month_name[after]
            save_new(
                None,
                Event(
                    entity=entity,
                    event_type=Event.REGISTER_CHANGE,
                    field_key=row_key,
                    event_date=checked.date(),
                    description=(
                        f"The register's {name} changed from {_shown(before)} to {_shown(after)} "
                        f"between the checks of {_nzdate(timezone.localtime(previous.checked_at))} "
                        f"and {_nzdate(checked)}. Ake's record shows "
                        f"{_shown(row.ours if row else '')}."
                    ),
                    source="Register sync",
                ),
            )

    for event in entity.events.filter(
        event_type=Event.REGISTER_CORRECTION, status=Event.Status.OPEN
    ):
        row = find_row(sections, event.field_key)
        if row and row.state == MATCH:
            event.status = Event.Status.CLOSED
            event.closed_on = checked.date()
            event.close_reason = (
                f"The register check of {_nzdate(checked)} now agrees with Ake's record."
            )
            save_changes(None, event, reason=event.close_reason, action="end")


# --- acting on a mismatch -----------------------------------------------------------


@transaction.atomic
def accept_register_value(user, entity, row, snapshot, reason):
    """Change ONE field on the company to the register's value. Audited, reason required."""
    if row.state != MISMATCH or not row.accept_field:
        raise ValueError("This value can't be accepted from the register.")
    checked = _nzdate(timezone.localtime(snapshot.checked_at))
    previous_month = entity.annual_return_month
    setattr(entity, row.accept_field, row.accept_value)
    entity.full_clean(exclude=["client_manager"])
    entry = save_changes(
        user,
        entity,
        reason=reason,
        action="register_accepted",
        extra_after={"Source": f"Register check of {checked}"},
    )
    if row.accept_field == "annual_return_month":
        AnnualReturnMonthChange.objects.create(
            entity=entity,
            previous_month=previous_month,
            new_month=entity.annual_return_month,
            reason=f"Accepted the register's value (check of {checked}). {reason}",
            recorded_by=user,
        )
    return entry


def open_correction(user, entity, row, snapshot, note=""):
    """Ake's record is right: open an event to get the register corrected."""
    checked = timezone.localtime(snapshot.checked_at)
    description = (
        f"{row.label}: the register shows {_shown(row.register)}; "
        f"Ake's record shows {_shown(row.ours)} and is right "
        f"(register check of {_nzdate(checked)})."
    )
    if note:
        description += f" {note}"
    return save_new(
        user,
        Event(
            entity=entity,
            event_type=Event.REGISTER_CORRECTION,
            field_key=row.key,
            event_date=timezone.localdate(),
            description=description,
            source="Mismatch view",
        ),
    )
