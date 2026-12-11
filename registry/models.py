"""The data model from section 5 of the design document.

Stage 1 has screens for companies, roles, people, officers, shareholdings and
addresses. The other tables are created now so later stages don't need a
rebuild; where their detail is still uncertain they are kept minimal and
marked "MINIMAL" below.

Rules that apply to every table here:
* nothing is deleted - records are ended or archived with a date and a reason,
  and the database refuses DELETE (see migrations/0002_database_guards.py);
* every foreign key uses PROTECT, so removing one record can never remove another.
"""

import calendar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

MONTHS = [(i, calendar.month_name[i]) for i in range(1, 13)]
# The Companies Office is not expected to allocate these as annual return
# months. They are allowed in the data but flagged for someone to check.
MONTHS_TO_CHECK = {12, 1}

USER = settings.AUTH_USER_MODEL


class Stamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class EntityChild(Stamped):
    """A record that belongs to one company."""

    class Meta:
        abstract = True

    def audit_entity(self):
        return self.entity


# --- entities -----------------------------------------------------------------


class Entity(Stamped):
    """One row per company. Called "entity" so trusts can be added later without a rebuild."""

    class Type(models.TextChoices):
        COMPANY = "company", "NZ limited company"
        TRUST = "trust", "Trust"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        REGISTERED = "registered", "Registered"
        IN_LIQUIDATION = "in_liquidation", "In liquidation"
        IN_RECEIVERSHIP = "in_receivership", "In receivership"
        REMOVED = "removed", "Removed"

    class Office(models.TextChoices):
        WHAKATANE = "whakatane", "Whakatāne"
        KREA = "krea", "KREA"

    name = models.CharField(max_length=255)
    entity_type = models.CharField(
        "type", max_length=20, choices=Type.choices, default=Type.COMPANY
    )
    company_number = models.CharField(
        max_length=20,
        blank=True,
        validators=[RegexValidator(r"^\d+$", "Digits only.")],
    )
    nzbn = models.CharField(
        "NZBN",
        max_length=13,
        blank=True,
        validators=[RegexValidator(r"^\d{13}$", "An NZBN is 13 digits.")],
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REGISTERED)
    incorporation_date = models.DateField(null=True, blank=True)
    annual_return_month = models.PositiveSmallIntegerField(
        choices=MONTHS,
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    office = models.CharField(max_length=20, choices=Office.choices)
    # Can be empty: some companies are imported before their manager has an account.
    client_manager = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="managed_entities"
    )
    fyi_client_link = models.URLField("FYI client link", max_length=500, blank=True)
    notes = models.TextField(blank=True)
    archived_on = models.DateField(null=True, blank=True)
    archive_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "company"
        verbose_name_plural = "companies"
        constraints = [
            models.UniqueConstraint(
                fields=["company_number"],
                condition=~Q(company_number=""),
                name="unique_company_number",
            ),
            models.UniqueConstraint(fields=["nzbn"], condition=~Q(nzbn=""), name="unique_nzbn"),
        ]

    def __str__(self):
        return self.name

    def audit_entity(self):
        return self

    @property
    def is_archived(self):
        return self.archived_on is not None

    @property
    def month_needs_checking(self):
        return self.annual_return_month in MONTHS_TO_CHECK


class AnnualReturnMonthChange(models.Model):
    """History of a company's annual return month. Append-only."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="month_changes")
    previous_month = models.PositiveSmallIntegerField(choices=MONTHS, null=True, blank=True)
    new_month = models.PositiveSmallIntegerField(choices=MONTHS, null=True, blank=True)
    changed_on = models.DateField(default=timezone.localdate)
    reason = models.TextField(blank=True)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_on", "-id"]

    def __str__(self):
        return f"{self.entity}: annual return month"


class EntityRole(EntityChild):
    """Which of roles A, B and C Ake holds for a company, and when."""

    class RoleType(models.TextChoices):
        A = "A", "A – Registered office"
        B = "B", "B – Files annual return"
        C = "C", "C – Keeps registers and minutes"

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="roles")
    role = models.CharField(max_length=1, choices=RoleType.choices)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)
    ignition_service_link = models.URLField(max_length=500, blank=True)

    END_DATE_FIELD = "end_date"

    class Meta:
        ordering = ["role", "start_date"]
        verbose_name = "role"

    def __str__(self):
        return f"{self.entity}: role {self.role}"


# --- people -------------------------------------------------------------------


class Person(Stamped):
    """A person or a corporate holder.

    The fields in RESTRICTED_FIELDS are restricted personal information. Only
    the Administrator, Company secretarial and AML compliance officer roles
    see them. They are never written to the audit log; their history is kept
    in RestrictedFieldHistory instead.
    """

    class Kind(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        CORPORATE = "corporate", "Company or other body"

    RESTRICTED_FIELDS = ("date_of_birth", "residential_address", "identity_details")

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.INDIVIDUAL)
    full_name = models.CharField(max_length=255)
    company_number = models.CharField(
        max_length=20, blank=True, help_text="For a company or other body only."
    )
    email = models.EmailField(blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    residential_address = models.TextField(blank=True)
    identity_details = models.TextField(
        "identity check – what was sighted",
        blank=True,
        help_text=(
            "Record only what was sighted (for example “NZ passport”), the date it was "
            "sighted, and where the evidence is held. Do not enter document numbers, such "
            "as a passport or driver licence number."
        ),
    )
    archived_on = models.DateField(null=True, blank=True)
    archive_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["full_name"]
        verbose_name_plural = "people"

    def __str__(self):
        return self.full_name

    def audit_entity(self):
        return None

    def record_restricted_change(self, field, old, new, actor):
        RestrictedFieldHistory.objects.create(
            person=self,
            field=field,
            old_value="" if old is None else str(old),
            new_value="" if new is None else str(new),
            changed_by=actor,
        )


class RestrictedFieldHistory(models.Model):
    """Before and after values of restricted personal fields. Append-only.

    Shown only to the roles that may see restricted information. The audit log
    holds a matching entry that names the field but carries no values.
    """

    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="restricted_history")
    field = models.CharField(max_length=60)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    changed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        # Deliberately no values here: this text can end up in logs.
        return f"Restricted field change #{self.pk}"

    def field_label(self):
        label = str(Person._meta.get_field(self.field).verbose_name)
        return label[:1].upper() + label[1:]


class Officer(EntityChild):
    """A director appointment. The dates drive the 20-working-day deadline in a later stage."""

    class OfficerType(models.TextChoices):
        DIRECTOR = "director", "Director"

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="officers")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="appointments")
    officer_type = models.CharField(
        "position", max_length=20, choices=OfficerType.choices, default=OfficerType.DIRECTOR
    )
    appointed_on = models.DateField()
    ceased_on = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)
    consent_document_link = models.URLField(max_length=500, blank=True)

    END_DATE_FIELD = "ceased_on"

    class Meta:
        ordering = ["ceased_on", "appointed_on"]

    def __str__(self):
        return f"{self.person} – {self.get_officer_type_display()} of {self.entity}"


# --- shares -------------------------------------------------------------------


class ShareClass(EntityChild):
    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="share_classes")
    name = models.CharField(max_length=100, default="Ordinary")
    rights = models.TextField(blank=True)
    end_date = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)

    END_DATE_FIELD = "end_date"

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "share classes"

    def __str__(self):
        return f"{self.name} shares"

    def audit_label(self):
        return f"{self.entity}: {self.name} shares"


class Holding(EntityChild):
    """A parcel of shares held by one or more people jointly.

    The number of shares is never typed over. It is the sum of the holding's
    entries in the share ledger (ShareTransaction).
    """

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="holdings")
    share_class = models.ForeignKey(ShareClass, on_delete=models.PROTECT, related_name="holdings")
    holders = models.ManyToManyField(Person, through="HoldingHolder", related_name="holdings")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    END_DATE_FIELD = "end_date"

    class Meta:
        ordering = ["end_date", "id"]

    def __str__(self):
        return f"{self.holder_names()} – {self.share_class}"

    def audit_label(self):
        return f"{self.entity}: holding of {self.holder_names()} ({self.share_class})"

    def holder_names(self):
        if not self.pk:
            return "New holding"
        return " and ".join(str(p) for p in self.holders.all()) or "No holder recorded"

    def quantity(self):
        return sum(t.signed_quantity() for t in self.transactions.all())


class HoldingHolder(models.Model):
    holding = models.ForeignKey(Holding, on_delete=models.PROTECT)
    person = models.ForeignKey(Person, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["holding", "person"], name="unique_holder_per_holding")
        ]

    def __str__(self):
        return f"Holder of holding #{self.holding_id}"


class ShareTransaction(models.Model):
    """The share ledger. Append-only: a mistake is fixed with a correcting entry."""

    class Type(models.TextChoices):
        OPENING_BALANCE = "opening_balance", "Opening balance"
        ISSUE = "issue", "Issue"
        TRANSFER_IN = "transfer_in", "Transfer in"
        TRANSFER_OUT = "transfer_out", "Transfer out"
        CANCELLATION = "cancellation", "Cancellation"
        CORRECTION_INCREASE = "correction_increase", "Correction – increase"
        CORRECTION_DECREASE = "correction_decrease", "Correction – decrease"

    DECREASES = {Type.TRANSFER_OUT, Type.CANCELLATION, Type.CORRECTION_DECREASE}

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="share_transactions")
    holding = models.ForeignKey(Holding, on_delete=models.PROTECT, related_name="transactions")
    transaction_type = models.CharField("type", max_length=30, choices=Type.choices)
    quantity = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    transaction_date = models.DateField("date")
    other_holding = models.ForeignKey(
        Holding,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="For a transfer: the holding on the other side.",
    )
    document_link = models.URLField(max_length=500, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["transaction_date", "id"]
        verbose_name = "share ledger entry"
        verbose_name_plural = "share ledger entries"

    def __str__(self):
        return f"{self.get_transaction_type_display()} of {self.quantity}"

    def audit_label(self):
        return f"{self.entity}: {self.get_transaction_type_display()} of {self.quantity} shares"

    def audit_entity(self):
        return self.entity

    def signed_quantity(self):
        return -self.quantity if self.transaction_type in self.DECREASES else self.quantity


# --- addresses ----------------------------------------------------------------


class Address(EntityChild):
    class AddressType(models.TextChoices):
        REGISTERED_OFFICE = "registered_office", "Registered office"
        ADDRESS_FOR_SERVICE = "address_for_service", "Address for service"
        ADDRESS_FOR_RECORDS = "address_for_records", "Address for records"

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="addresses")
    address_type = models.CharField("type", max_length=30, choices=AddressType.choices)
    # MINIMAL: one text field, as the register supplies it today (data contract v0).
    address = models.TextField()
    is_ake_address = models.BooleanField("is Ake's address", default=False)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)

    END_DATE_FIELD = "effective_to"

    class Meta:
        ordering = ["address_type", "effective_to", "-effective_from"]
        verbose_name_plural = "addresses"

    def __str__(self):
        return f"{self.entity}: {self.get_address_type_display().lower()}"


# --- tables for later stages --------------------------------------------------


class RegisterSnapshot(models.Model):
    """What the Companies Register said at each sync (stage 2). Append-only.

    n8n posts these; the app never calls the register itself. `raw` keeps the
    JSON exactly as received, so nothing is lost when the shape grows. The
    other columns are the parts the app understands today. `supplied` lists
    which of them were actually in the JSON: a missing field means "not
    supplied", never "empty on the register".

    `entity` is the company matched by NZBN when the snapshot arrived. Because
    this table is never updated, screens find a company's snapshots by NZBN,
    so a snapshot that arrived before its company was added still shows up.

    `raw` is never shown on a screen. When later versions of the snapshot carry
    director residential addresses, they will sit in `raw` only until a
    restricted place is built for them.
    """

    entity = models.ForeignKey(
        Entity, on_delete=models.PROTECT, null=True, blank=True, related_name="register_snapshots"
    )
    nzbn = models.CharField(max_length=13)
    checked_at = models.DateTimeField()
    raw = models.JSONField()
    received_at = models.DateTimeField(default=timezone.now)
    company_number = models.CharField(max_length=20, blank=True)
    legal_name = models.CharField(max_length=255, blank=True)
    entity_status = models.CharField(max_length=60, blank=True)
    registration_date = models.DateField(null=True, blank=True)
    registered_address = models.TextField(blank=True)
    annual_return_month = models.PositiveSmallIntegerField(null=True, blank=True)
    annual_return_last_filed = models.DateField(null=True, blank=True)
    directors_count = models.PositiveIntegerField(null=True, blank=True)
    shareholders_count = models.PositiveIntegerField(null=True, blank=True)
    total_shares = models.PositiveBigIntegerField(null=True, blank=True)
    companies_office_url = models.URLField(max_length=500, blank=True)
    supplied = models.JSONField(default=list)
    not_understood = models.JSONField(default=list)

    class Meta:
        ordering = ["-checked_at"]
        constraints = [
            models.UniqueConstraint(fields=["nzbn", "checked_at"], name="unique_snapshot")
        ]

    def __str__(self):
        return f"Register snapshot {self.nzbn} at {self.checked_at:%d/%m/%Y %H:%M}"


class IgnoredRegisterCompany(Stamped):
    """A register snapshot's company that Ake has decided not to track, and why.

    Snapshots for the NZBN are still stored. Ending this record puts the
    company back on the unmatched list.
    """

    nzbn = models.CharField("NZBN", max_length=13)
    legal_name = models.CharField(max_length=255, blank=True)
    reason = models.TextField()
    ignored_on = models.DateField(default=timezone.localdate)
    ignored_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["legal_name", "nzbn"]
        verbose_name = "ignored register company"
        verbose_name_plural = "ignored register companies"
        constraints = [
            models.UniqueConstraint(
                fields=["nzbn"], condition=Q(ended_on__isnull=True), name="unique_active_ignore"
            )
        ]

    def __str__(self):
        return f"Ignored register company {self.legal_name or self.nzbn}"

    def audit_entity(self):
        return None


class Filing(EntityChild):
    """An annual return or change filing (stage 3). The database refuses any change once lodged.

    The steps for an annual return:
    draft -> awaiting client -> client confirmed -> approved -> lodged.
    "Approved" needs a named Approver who didn't prepare the filing. The
    approval lapses if the company's details change afterwards.
    """

    class FilingType(models.TextChoices):
        ANNUAL_RETURN = "annual_return", "Annual return"
        DIRECTOR_CHANGE = "director_change", "Director change"
        ADDRESS_CHANGE = "address_change", "Address change"
        SHARE_CHANGE = "share_change", "Share change"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        AWAITING_CLIENT = "awaiting_client", "Awaiting client confirmation"
        CONFIRMED = "confirmed", "Client confirmed – awaiting approval"
        APPROVED = "approved", "Approved – ready to file"
        FILING_REQUESTED = "filing_requested", "Filing requested"
        LODGED = "lodged", "Lodged"
        FAILED = "failed", "Filing failed"
        CANCELLED = "cancelled", "Cancelled"

    class PackStatus(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        PREPARED = "prepared", "Prepared"
        SENT = "sent", "Sent to client"
        RETURNED = "returned", "Returned by client"

    class ConfirmationMethod(models.TextChoices):
        E_SIGN = "e_sign", "E-sign"
        EMAIL = "email", "Email"
        PHONE = "phone", "Phone"
        IN_PERSON = "in_person", "In person"

    class LodgementMethod(models.TextChoices):
        MANUAL = "manual", "Filed by Ake on the Companies Office website"
        OUTSIDE_AKE = "outside_ake", "Filed outside Ake"
        CONNECTION = "connection", "Filed through the filing connection"
        SIMULATED = "simulated", "Simulated (development only)"

    # Statuses from which nothing more can happen.
    FINISHED = {Status.LODGED, Status.CANCELLED}
    # Statuses that carry a current approval.
    HOLDS_APPROVAL = {Status.APPROVED, Status.FAILED}

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="filings")
    filing_type = models.CharField(max_length=30, choices=FilingType.choices)
    period_year = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="For an annual return: the year it is for."
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    prepared_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Status of the confirmation pack only. Generating the documents is stage 7.
    pack_status = models.CharField(
        "confirmation pack", max_length=20, choices=PackStatus.choices, default="not_started"
    )
    client_confirmed_on = models.DateField(null=True, blank=True)
    client_confirmation_method = models.CharField(
        max_length=20, choices=ConfirmationMethod.choices, blank=True
    )
    client_confirmation_link = models.URLField(
        "client confirmation document link", max_length=500, blank=True
    )
    client_confirmed_at = models.DateTimeField(
        "client confirmation recorded at", null=True, blank=True
    )
    client_confirmation_recorded_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approver = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # A fingerprint of the company's details at approval, used to tell if they changed since.
    approved_details_fingerprint = models.CharField(max_length=64, blank=True, editable=False)
    filing_requested_at = models.DateTimeField(null=True, blank=True)
    filing_requested_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    filing_error = models.TextField("last filing error", blank=True)
    lodgement_method = models.CharField(max_length=20, choices=LodgementMethod.choices, blank=True)
    lodged_on = models.DateField(null=True, blank=True)
    lodged_at = models.DateTimeField("lodged at (exact time, if known)", null=True, blank=True)
    lodged_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    lodged_by_other = models.CharField("lodged by (outside Ake)", max_length=255, blank=True)
    lodgement_recorded_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    mbie_reference = models.CharField("MBIE reference", max_length=100, blank=True)
    fee = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    evidence_link = models.URLField(max_length=500, blank=True)
    cancelled_on = models.DateField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-period_year", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "period_year"],
                condition=Q(filing_type="annual_return") & ~Q(status="cancelled"),
                name="one_annual_return_per_year",
            )
        ]

    def __str__(self):
        return f"{self.entity}: {self.get_filing_type_display()} {self.period_year or ''}".strip()

    @property
    def is_finished(self):
        return self.status in self.FINISHED

    def lodged_date(self):
        if self.lodged_on:
            return self.lodged_on
        return timezone.localtime(self.lodged_at).date() if self.lodged_at else None

    def lodged_by_label(self):
        return self.lodged_by_other or (str(self.lodged_by) if self.lodged_by else "")


class AnnualReturnReminder(EntityChild):
    """Whether the Companies Office reminder email arrived for a company's return. A tick."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="return_reminders")
    period_year = models.PositiveSmallIntegerField()
    received = models.BooleanField("Companies Office reminder received", default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["entity", "period_year"], name="one_reminder_per_year")
        ]
        verbose_name = "annual return reminder"

    def __str__(self):
        return f"{self.entity}: Companies Office reminder {self.period_year}"


class AppSetting(Stamped):
    """A setting an Administrator can change on screen, so it isn't a number in the code."""

    ANNUAL_RETURN_FEE = "annual_return_fee"
    LABELS = {ANNUAL_RETURN_FEE: "Annual return filing fee"}

    key = models.CharField(max_length=60, unique=True)
    value = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "setting"

    def __str__(self):
        return self.LABELS.get(self.key, self.key)

    def audit_entity(self):
        return None


class DeadlineRule(Stamped):
    """Working-day counts for statutory deadlines (phase 2). MINIMAL."""

    event_type = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=255)
    working_days = models.PositiveSmallIntegerField()
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.description


class Event(EntityChild):
    """A change event for a company (stages 2 and 7). MINIMAL.

    Stage 2 opens two kinds:
    * "register_change": the register changed between two snapshots and Ake's
      records don't explain it. Someone needs to look.
    * "register_correction": Ake's record is right and the register needs correcting.
    """

    REGISTER_CHANGE = "register_change"
    REGISTER_CORRECTION = "register_correction"
    TYPE_LABELS = {
        REGISTER_CHANGE: "Register changed – not explained by Ake's records",
        REGISTER_CORRECTION: "Register needs correcting",
    }

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="events")
    event_type = models.CharField(max_length=60)
    # Which compared field the event is about, for register events.
    field_key = models.CharField(max_length=60, blank=True)
    event_date = models.DateField()
    description = models.TextField(blank=True)
    source = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    closed_on = models.DateField(null=True, blank=True)
    close_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["status", "-event_date", "-id"]

    def __str__(self):
        return f"{self.entity}: {self.type_label()}"

    def type_label(self):
        return self.TYPE_LABELS.get(self.event_type, self.event_type.replace("_", " ").capitalize())

    @property
    def is_open(self):
        return self.status == self.Status.OPEN


class Deadline(Stamped):
    """A statutory deadline opened by an event. MINIMAL."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        MET = "met", "Met"
        MISSED = "missed", "Missed"
        NOT_REQUIRED = "not_required", "Not required"

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="deadlines")
    rule = models.ForeignKey(DeadlineRule, on_delete=models.PROTECT, null=True, blank=True)
    description = models.CharField(max_length=255)
    due_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    completed_on = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.description

    def audit_entity(self):
        return self.event.entity


class Document(EntityChild):
    """A pointer to a document. The file itself stays in FYI."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="documents")
    document_type = models.CharField(max_length=100)
    title = models.CharField(max_length=255, blank=True)
    document_date = models.DateField(null=True, blank=True)
    fyi_link = models.URLField("FYI link", max_length=500, blank=True)
    retention_date = models.DateField(null=True, blank=True)
    archived_on = models.DateField(null=True, blank=True)
    archive_reason = models.TextField(blank=True)

    def __str__(self):
        return self.title or self.document_type


class RecordsLocation(EntityChild):
    """Where each class of s 189 record is held for a company (stage 4). MINIMAL."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="records_locations")
    record_class = models.CharField(max_length=100)
    location = models.TextField()
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.entity}: {self.record_class}"


class InboundMail(EntityChild):
    """A legal document received for a company (stage 4). MINIMAL."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="inbound_mail")
    received_on = models.DateField()
    sender = models.CharField(max_length=255)
    document_type = models.CharField(max_length=100)
    urgent = models.BooleanField(default=False)
    logged_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    fyi_link = models.URLField("FYI link", max_length=500, blank=True)
    who_was_told = models.CharField(max_length=255, blank=True)
    client_told_at = models.DateTimeField(null=True, blank=True)
    client_manager_told_at = models.DateTimeField(null=True, blank=True)
    client_acknowledged_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "inbound mail"

    def __str__(self):
        return f"{self.entity}: {self.document_type} received {self.received_on:%d/%m/%Y}"


class InspectionRequest(EntityChild):
    """A request to inspect company records (stage 4). MINIMAL."""

    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="inspection_requests")
    requested_by = models.CharField(max_length=255)
    what_was_requested = models.TextField()
    notice_date = models.DateField()
    produced_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.entity}: inspection request {self.notice_date:%d/%m/%Y}"


class AmlStatus(EntityChild):
    """Customer due diligence status for a company (stage 4). MINIMAL.

    Links to Ake's AML records; it doesn't redo identity checks.
    """

    class CddStatus(models.TextChoices):
        NOT_CHECKED = "not_checked", "Not checked"
        CURRENT = "current", "Current"
        REVIEW_DUE = "review_due", "Review due"
        LAPSED = "lapsed", "Lapsed"

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    entity = models.OneToOneField(Entity, on_delete=models.PROTECT, related_name="aml_status")
    cdd_status = models.CharField(
        "CDD status", max_length=20, choices=CddStatus.choices, default=CddStatus.NOT_CHECKED
    )
    risk_rating = models.CharField(max_length=10, choices=Risk.choices, blank=True)
    last_review = models.DateField(null=True, blank=True)
    next_review = models.DateField(null=True, blank=True)
    evidence_location = models.CharField(max_length=500, blank=True)
    owner = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        verbose_name = "AML status"
        verbose_name_plural = "AML statuses"

    def __str__(self):
        return f"{self.entity}: AML status"


class AuthorityLink(EntityChild):
    """Whether a company is linked to Ake's Companies Office organisation account. MINIMAL."""

    entity = models.OneToOneField(Entity, on_delete=models.PROTECT, related_name="authority_link")
    linked = models.BooleanField(default=False)
    linked_on = models.DateField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.entity}: authority link"


class Template(Stamped):
    """Ake's own resolutions and letters with merge fields (stage 7). MINIMAL."""

    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=60, blank=True)
    body = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["name", "version"], name="unique_template_version")
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"
