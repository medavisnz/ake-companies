"""Screens for the annual return cycle: the due list, a filing's page and its steps."""

import datetime
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts import access
from accounts.models import User
from audit.models import AuditLog
from audit.services import save_changes, save_new

from . import filings, register
from .forms import DateInput
from .models import MONTHS, AnnualReturnReminder, AppSetting, Entity, Filing, RegisterSnapshot
from .returns import due_date, next_return, return_expected
from .views import _current_roles, _form_page, _require, _with_last_return

ANNUAL = Filing.FilingType.ANNUAL_RETURN


def _not_in_future(value):
    if value > timezone.localdate():
        raise forms.ValidationError("The date can't be in the future.")
    return value


# --- the monthly due list --------------------------------------------------------------


def due_list(request):
    """Companies whose annual return is due in a month, and anything unfiled from earlier."""
    user = request.user
    _require(access.can_view_due_list(user))
    today = timezone.localdate()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        first = datetime.date(year, month, 1)
    except ValueError:
        raise Http404 from None
    only_b = request.GET.get("role") == "B"
    open_any = access.can_open_any_company(user)
    escalation_day = datetime.date(year, month, 20)

    entities = list(
        _with_last_return(
            Entity.objects.filter(archived_on__isnull=True)
            .select_related("client_manager")
            .prefetch_related("roles", "filings", "return_reminders")
        )
    )
    latest_filed = {}
    for nzbn, filed in RegisterSnapshot.objects.order_by("checked_at").values_list(
        "nzbn", "annual_return_last_filed"
    ):
        latest_filed[nzbn] = filed

    def row_for(entity, for_year):
        filing = next(
            (
                f
                for f in entity.filings.all()
                if f.filing_type == ANNUAL
                and f.period_year == for_year
                and f.status != Filing.Status.CANCELLED
            ),
            None,
        )
        reminder = next(
            (r for r in entity.return_reminders.all() if r.period_year == for_year), None
        )
        lodged = bool(filing and filing.status == Filing.Status.LODGED)
        register_filed = latest_filed.get(entity.nzbn) if entity.nzbn else None
        return {
            "entity": entity,
            "year": for_year,
            "due": due_date(for_year, entity.annual_return_month),
            "roles": _current_roles(entity, today),
            "filing": filing,
            "lodged": lodged,
            "reminder": bool(reminder and reminder.received),
            "can_open": open_any or access.can_open_company(user, entity),
            # The register says a return was filed that year but Ake has no lodged record.
            "register_filed": register_filed
            if (not lodged and register_filed and register_filed.year == for_year)
            else None,
        }

    rows, earlier = [], []
    for entity in entities:
        if entity.annual_return_month == month and return_expected(entity, year):
            row = row_for(entity, year)
            row["escalate"] = not row["lodged"] and today >= escalation_day
            row["overdue"] = not row["lodged"] and today > row["due"]
            rows.append(row)
        upcoming = next_return(entity, entity.last_return_year, today)
        if upcoming and upcoming.overdue and upcoming.due < first:
            row = row_for(entity, upcoming.year)
            row["outstanding"] = upcoming.outstanding
            earlier.append(row)
    if only_b:
        rows = [row for row in rows if "B" in row["roles"]]
        earlier = [row for row in earlier if "B" in row["roles"]]
    rows.sort(key=lambda row: row["entity"].name.lower())
    earlier.sort(key=lambda row: (row["due"], row["entity"].name.lower()))

    previous = first - datetime.timedelta(days=1)
    following = (first + datetime.timedelta(days=32)).replace(day=1)
    return render(
        request,
        "registry/due_list.html",
        {
            "rows": rows,
            "earlier": earlier,
            "year": year,
            "month": month,
            "month_name": first.strftime("%B"),
            "months": MONTHS,
            "years": range(today.year - 2, today.year + 2),
            "only_b": only_b,
            "previous": previous,
            "following": following,
            "escalation_day": escalation_day,
            "past_escalation": today >= escalation_day,
            "can_prepare": access.can_prepare_filings(user),
            "counts": {
                "due": len(rows),
                "lodged": sum(1 for row in rows if row["lodged"]),
                "escalate": sum(1 for row in rows if row["escalate"]),
                "reminders": sum(1 for row in rows if row["reminder"]),
            },
        },
    )


@require_POST
def reminder_toggle(request, pk):
    """Tick or untick "Companies Office reminder received" for a company and year."""
    _require(access.can_prepare_filings(request.user))
    entity = get_object_or_404(Entity, pk=pk)
    try:
        year = int(request.POST.get("year", ""))
    except ValueError:
        raise Http404 from None
    received = request.POST.get("received") == "1"
    reminder = AnnualReturnReminder.objects.filter(entity=entity, period_year=year).first()
    if reminder is None:
        save_new(
            request.user, AnnualReturnReminder(entity=entity, period_year=year, received=received)
        )
    else:
        reminder.received = received
        save_changes(request.user, reminder)
    back = request.POST.get("back", "")
    if url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("due-list")


@require_POST
def return_start(request, pk):
    _require(access.can_prepare_filings(request.user))
    entity = get_object_or_404(Entity, pk=pk)
    try:
        year = int(request.POST.get("year", ""))
    except ValueError:
        raise Http404 from None
    if not return_expected(entity, year):
        messages.error(request, f"No {year} annual return is expected for this company.")
        return redirect("company-detail", pk=entity.pk)
    try:
        filing = filings.start_return(request.user, entity, year)
    except filings.FilingRuleError as problem:
        messages.error(request, str(problem))
        existing = filings.open_return(entity, year)
        return redirect("filing-detail", pk=existing.pk) if existing else redirect("due-list")
    return redirect("filing-detail", pk=filing.pk)


# --- one filing ----------------------------------------------------------------------------


def _get_filing(request, pk):
    filing = get_object_or_404(
        Filing.objects.select_related(
            "entity", "prepared_by", "approver", "lodged_by", "client_confirmation_recorded_by"
        ),
        pk=pk,
    )
    _require(access.can_open_company(request.user, filing.entity))
    return filing


def filing_detail(request, pk):
    filing = _get_filing(request, pk)
    user, entity = request.user, filing.entity
    status = filing.status
    before_approval = status in (Filing.Status.DRAFT, Filing.Status.AWAITING_CLIENT)
    holds_approval = status in Filing.HOLDS_APPROVAL
    can_prepare = access.can_prepare_filings(user)
    blockers = filings.approval_blockers(filing) if status == Filing.Status.CONFIRMED else []
    my_blockers = (
        filings.approval_blockers(filing, user)
        if status == Filing.Status.CONFIRMED and access.can_approve_filings(user)
        else []
    )
    today = timezone.localdate()
    return render(
        request,
        "registry/filing_detail.html",
        {
            "filing": filing,
            "entity": entity,
            "due": due_date(filing.period_year, entity.annual_return_month)
            if filing.period_year and entity.annual_return_month
            else None,
            "files_for_company": "B" in _current_roles(entity, today),
            "mismatch": register.has_unresolved_mismatch(entity),
            "blockers": blockers,
            "show_approve": status == Filing.Status.CONFIRMED and access.can_approve_filings(user),
            "my_blockers": my_blockers,
            "can_pack": can_prepare and not filing.is_finished,
            "can_confirm": before_approval and access.can_record_client_confirmation(user, entity),
            "can_lodge": can_prepare and holds_approval,
            "can_outside": can_prepare
            and not filing.is_finished
            and status != Filing.Status.FILING_REQUESTED,
            "can_cancel": can_prepare
            and not filing.is_finished
            and status != Filing.Status.FILING_REQUESTED,
            "can_simulate": can_prepare
            and status == Filing.Status.FILING_REQUESTED
            and filings.simulation_on(),
            "simulation_on": filings.simulation_on(),
            "pack_choices": Filing.PackStatus.choices,
            "history": AuditLog.objects.filter(object_type="filing", object_id=filing.pk),
        },
    )


def _fail(request, filing, problem):
    messages.error(request, str(problem))
    return redirect("filing-detail", pk=filing.pk)


@require_POST
def filing_pack(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    choice = request.POST.get("pack_status")
    if choice not in Filing.PackStatus.values:
        raise Http404
    try:
        filings.set_pack_status(request.user, filing, choice)
    except filings.FilingRuleError as problem:
        return _fail(request, filing, problem)
    messages.success(request, "Confirmation pack status saved.")
    return redirect("filing-detail", pk=filing.pk)


class ClientConfirmationForm(forms.Form):
    confirmed_on = forms.DateField(
        label="Date the client confirmed",
        widget=DateInput(),
        initial=timezone.localdate,
        validators=[_not_in_future],
    )
    method = forms.ChoiceField(label="How", choices=Filing.ConfirmationMethod.choices)
    link = forms.URLField(
        label="Link to the document",
        max_length=500,
        help_text="The signed document, email or file note in FYI.",
    )


def filing_confirm(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_record_client_confirmation(request.user, filing.entity))
    form = ClientConfirmationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            filings.record_client_confirmation(
                request.user, filing, data["confirmed_on"], data["method"], data["link"]
            )
        except filings.FilingRuleError as problem:
            return _fail(request, filing, problem)
        messages.success(request, "Client confirmation recorded. The filing now needs approval.")
        return redirect("filing-detail", pk=filing.pk)
    return _form_page(
        request,
        form,
        f"Record client confirmation: {filing.period_year} annual return",
        filing.entity,
        intro="Record that the client has confirmed the company's details are right. "
        "You are recorded as the person who entered this.",
    )


@require_POST
def filing_approve(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_approve_filings(request.user))
    try:
        filings.approve(request.user, filing)
    except filings.FilingRuleError as problem:
        return _fail(request, filing, problem)
    messages.success(request, "Approved. The return can now be filed.")
    return redirect("filing-detail", pk=filing.pk)


class ManualLodgementForm(forms.Form):
    lodged_on = forms.DateField(
        label="Date lodged",
        widget=DateInput(),
        initial=timezone.localdate,
        validators=[_not_in_future],
    )
    reference = forms.CharField(
        label="Companies Office reference", max_length=100, help_text="From the confirmation."
    )
    lodged_by = forms.ModelChoiceField(label="Who lodged it", queryset=User.objects.none())
    fee = forms.DecimalField(label="Fee paid", max_digits=8, decimal_places=2, min_value=0)
    evidence_link = forms.URLField(
        label="Link to the evidence",
        max_length=500,
        help_text="The Companies Office confirmation or receipt saved in FYI.",
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lodged_by"].queryset = User.objects.filter(
            is_active=True, role_assignments__ended_at__isnull=True
        ).distinct()
        self.fields["lodged_by"].initial = user
        fee = filings.annual_return_fee()
        if fee is not None:
            self.fields["fee"].initial = fee
            self.fields["fee"].help_text = "Filled in from the fee setting. Change it if different."
        else:
            self.fields[
                "fee"
            ].help_text = "No standard fee has been set yet (an Administrator sets it in Settings)."


def filing_lodge_manual(request, pk):
    """Record a return Ake filed by hand on the Companies Office website."""
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    form = ManualLodgementForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            filings.record_manual_lodgement(
                request.user,
                filing,
                lodged_on=data["lodged_on"],
                reference=data["reference"],
                lodged_by=data["lodged_by"],
                fee=data["fee"],
                evidence_link=data["evidence_link"],
            )
        except filings.FilingRuleError as problem:
            return _fail(request, filing, problem)
        messages.success(request, "Recorded as lodged. The filing can no longer be changed.")
        return redirect("filing-detail", pk=filing.pk)
    return _form_page(
        request,
        form,
        f"Record as lodged manually: {filing.period_year} annual return",
        filing.entity,
        intro="Use this after filing the return by hand on the Companies Office website. "
        "Check every detail: once saved, a lodged filing can't be changed.",
    )


class OutsideAkeForm(forms.Form):
    lodged_on = forms.DateField(
        label="Date lodged",
        widget=DateInput(),
        initial=timezone.localdate,
        validators=[_not_in_future],
    )
    lodged_by_other = forms.CharField(
        label="Who lodged it",
        max_length=255,
        help_text="For example “the client” or the name of their lawyer's firm.",
    )
    reference = forms.CharField(label="Companies Office reference", max_length=100, required=False)
    fee = forms.DecimalField(
        label="Fee paid", max_digits=8, decimal_places=2, min_value=0, required=False
    )
    evidence_link = forms.URLField(label="Link to the evidence", max_length=500, required=False)
    note = forms.CharField(
        label="How Ake knows", widget=forms.Textarea(attrs={"rows": 2}), required=False
    )


def filing_lodged_outside(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    form = OutsideAkeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            filings.record_filed_outside_ake(request.user, filing, **data)
        except filings.FilingRuleError as problem:
            return _fail(request, filing, problem)
        messages.success(request, "Recorded as filed outside Ake.")
        return redirect("filing-detail", pk=filing.pk)
    return _form_page(
        request,
        form,
        f"Record as filed outside Ake: {filing.period_year} annual return",
        filing.entity,
        intro="Use this when someone other than Ake filed the return. No Ake approval is "
        "needed. Once saved, a lodged filing can't be changed.",
    )


@require_POST
def filing_request(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    try:
        filings.request_filing(request.user, filing)
    except filings.FilingRuleError as problem:
        return _fail(request, filing, problem)
    messages.success(request, "Filing requested (development simulation: nothing was sent).")
    return redirect("filing-detail", pk=filing.pk)


@require_POST
def filing_simulate(request, pk):
    """Development only: give a requested filing a made-up result."""
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    if not filings.simulation_on():
        raise Http404
    outcome = request.POST.get("outcome")
    try:
        filings.apply_filing_result(
            filing,
            outcome=outcome,
            reference=f"SIMULATED-{filing.pk}",
            fee=filings.annual_return_fee(),
            error="Made-up failure for testing.",
            simulated=True,
            actor=request.user,
        )
    except filings.FilingRuleError as problem:
        return _fail(request, filing, problem)
    messages.success(request, "Simulated result recorded.")
    return redirect("filing-detail", pk=filing.pk)


class CancelForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))


def filing_cancel(request, pk):
    filing = _get_filing(request, pk)
    _require(access.can_prepare_filings(request.user))
    form = CancelForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            filings.cancel(request.user, filing, form.cleaned_data["reason"])
        except filings.FilingRuleError as problem:
            return _fail(request, filing, problem)
        messages.success(request, "Filing cancelled. It is kept, marked as cancelled.")
        return redirect("filing-detail", pk=filing.pk)
    return _form_page(
        request,
        form,
        f"Cancel the {filing.period_year} annual return",
        filing.entity,
        intro="The filing is kept and marked as cancelled. A new one can be started for the "
        "same year afterwards.",
    )


# --- settings (Administrator) ----------------------------------------------------------------


class SettingsForm(forms.Form):
    annual_return_fee = forms.DecimalField(
        label="Annual return filing fee",
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0"),
        required=False,
        help_text="Used to fill in the fee when a lodgement is recorded. State in the reason "
        "whether it includes GST and where the figure comes from.",
    )
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))


def app_settings(request):
    _require(access.can_change_settings(request.user))
    current = filings.annual_return_fee()
    form = SettingsForm(request.POST or None, initial={"annual_return_fee": current})
    if request.method == "POST" and form.is_valid():
        value = form.cleaned_data["annual_return_fee"]
        text = "" if value is None else str(value)
        setting = AppSetting.objects.filter(key=AppSetting.ANNUAL_RETURN_FEE).first()
        if setting is None:
            save_new(
                request.user,
                AppSetting(key=AppSetting.ANNUAL_RETURN_FEE, value=text),
                reason=form.cleaned_data["reason"],
            )
        else:
            setting.value = text
            save_changes(request.user, setting, reason=form.cleaned_data["reason"])
        messages.success(request, "Settings saved.")
        return redirect("app-settings")
    return render(
        request,
        "registry/settings.html",
        {
            "form": form,
            "history": AuditLog.objects.filter(object_type="appsetting")[:50],
        },
    )
