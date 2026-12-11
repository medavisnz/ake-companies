"""Screens for the register check: the Passed/Mismatch view, events and unmatched snapshots."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts import access
from audit.services import end_record, save_changes, save_new

from . import register
from .forms import EndForm, EntityForm
from .models import Entity, Event, IgnoredRegisterCompany, RegisterSnapshot
from .views import _form_page, _get_entity, _record_month_change, _require


class ReasonForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))


class NoteForm(forms.Form):
    note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="For example how you know Ake's record is right, and who will contact the "
        "Companies Office.",
    )


def _editor(request, pk):
    entity = _get_entity(request, pk)
    _require(access.can_resolve_register_mismatches(request.user))
    return entity


def register_check(request, pk):
    """The Passed/Mismatch view. Open to everyone who can open the company's page."""
    entity = _get_entity(request, pk)
    snapshot, sections, overall = register.check(entity)
    return render(
        request,
        "registry/register_check.html",
        {
            "entity": entity,
            "snapshot": snapshot,
            "sections": sections,
            "overall": overall,
            "snapshot_count": register.snapshots_for(entity).count(),
            "can_resolve": access.can_resolve_register_mismatches(request.user),
            "events": entity.events.all()[:50],
        },
    )


def _mismatch_row(entity, field):
    snapshot, sections, _ = register.check(entity)
    row = register.find_row(sections, field) if sections else None
    if row is None or row.state != register.MISMATCH:
        raise Http404
    return snapshot, row


def register_accept(request, pk, field):
    """Accept the register's value for ONE field. Administrator and Company secretarial only."""
    entity = _editor(request, pk)
    snapshot, row = _mismatch_row(entity, field)
    if not row.accept_field:
        raise Http404
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            register.accept_register_value(
                request.user, entity, row, snapshot, form.cleaned_data["reason"]
            )
        except ValidationError as problem:
            form.add_error(None, "; ".join(problem.messages))
        else:
            messages.success(request, f"{row.label} changed to the register's value.")
            return redirect("register-check", pk=entity.pk)
    return render(
        request,
        "registry/register_action.html",
        {
            "entity": entity,
            "row": row,
            "form": form,
            "title": f"Accept the register's value: {row.label}",
            "intro": "This changes Ake's record for this one field to what the register shows. "
            "The change and your reason go in the audit log.",
            "button": "Accept the register's value",
        },
    )


def register_dispute(request, pk, field):
    """Ake's record is right: open an event to get the register corrected."""
    entity = _editor(request, pk)
    snapshot, row = _mismatch_row(entity, field)
    if row.correction:
        messages.info(request, "There is already an open event to get this corrected.")
        return redirect("register-check", pk=entity.pk)
    form = NoteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        register.open_correction(request.user, entity, row, snapshot, form.cleaned_data["note"])
        messages.success(request, "Event opened to get the register corrected.")
        return redirect("register-check", pk=entity.pk)
    return render(
        request,
        "registry/register_action.html",
        {
            "entity": entity,
            "row": row,
            "form": form,
            "title": f"Our record is right: {row.label}",
            "intro": "This opens an event to get the register corrected. Ake's record isn't "
            "changed. The mismatch stays until a later register check agrees with Ake's record.",
            "button": "Open the event",
        },
    )


def event_close(request, pk, event_pk):
    entity = _editor(request, pk)
    event = get_object_or_404(Event, pk=event_pk, entity=entity, status=Event.Status.OPEN)
    form = EndForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        event.status = Event.Status.CLOSED
        event.closed_on = form.cleaned_data["date"]
        event.close_reason = form.cleaned_data["reason"]
        end_record(request.user, event, event.close_reason)
        messages.success(request, "Event closed.")
        return redirect("register-check", pk=entity.pk)
    return _form_page(
        request,
        form,
        f"Close event: {event.type_label()}",
        entity,
        intro=event.description + " The event is kept and marked as closed.",
    )


# --- overview ---------------------------------------------------------------------


def register_overview(request):
    """Mismatches, companies never checked, open events and (for editors) unmatched snapshots."""
    user = request.user
    _require(access.can_view_register_overview(user))
    entities = (
        Entity.objects.filter(archived_on__isnull=True)
        .select_related("client_manager")
        .prefetch_related("addresses", "officers", "holdings__transactions", "events", "filings")
    )
    open_any = access.can_open_any_company(user)
    mismatched, never_checked, passed = [], [], 0
    latest = {}
    for snapshot in RegisterSnapshot.objects.order_by("checked_at"):
        latest[snapshot.nzbn] = snapshot
    for entity in entities:
        if not (open_any or access.can_open_company(user, entity)):
            continue
        snapshot = latest.get(entity.nzbn) if entity.nzbn else None
        if snapshot is None:
            never_checked.append(entity)
            continue
        sections = register.compare(entity, snapshot)
        if register.overall(sections) == register.MISMATCH:
            rows = [row for section in sections for row in section.mismatches]
            mismatched.append({"entity": entity, "snapshot": snapshot, "rows": rows})
        else:
            passed += 1
    events = Event.objects.filter(status=Event.Status.OPEN).select_related("entity")
    events = [e for e in events if open_any or access.can_open_company(user, e.entity)]
    can_resolve = access.can_resolve_register_mismatches(user)
    return render(
        request,
        "registry/register_overview.html",
        {
            "mismatched": mismatched,
            "never_checked": never_checked,
            "passed": passed,
            "events": events,
            "can_resolve": can_resolve,
            "unmatched": register.unmatched_snapshots() if can_resolve else [],
            "ignored": IgnoredRegisterCompany.objects.filter(ended_on__isnull=True)
            if can_resolve
            else [],
        },
    )


# --- unmatched snapshots (Administrator and Company secretarial) --------------------


def _unmatched(request, nzbn):
    _require(access.can_resolve_register_mismatches(request.user))
    for item in register.unmatched_snapshots():
        if item["snapshot"].nzbn == nzbn:
            return item["snapshot"]
    raise Http404


class LinkForm(forms.Form):
    company = forms.ModelChoiceField(
        queryset=Entity.objects.none(),
        help_text="Only companies with no NZBN recorded are listed. If the company already has "
        "a different NZBN, correct it on the company's page instead.",
    )
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].queryset = Entity.objects.filter(nzbn="", archived_on__isnull=True)


def _snapshot_intro(snapshot):
    checked = timezone.localtime(snapshot.checked_at).strftime("%d/%m/%Y")
    return (
        f"Register snapshot for {snapshot.legal_name or 'a company with no name supplied'}, "
        f"NZBN {snapshot.nzbn}, company number {snapshot.company_number or 'not supplied'}, "
        f"checked {checked}."
    )


def unmatched_link(request, nzbn):
    """Link the snapshot's NZBN to a company Ake already has."""
    snapshot = _unmatched(request, nzbn)
    form = LinkForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        entity = form.cleaned_data["company"]
        entity.nzbn = snapshot.nzbn
        save_changes(
            request.user,
            entity,
            reason=f"Linked to the register snapshot. {form.cleaned_data['reason']}",
        )
        messages.success(
            request, f"Linked to {entity.name}. The register check is now on its page."
        )
        return redirect("register-check", pk=entity.pk)
    return _form_page(
        request,
        form,
        "Link a register snapshot to a company",
        cancel_url="/register/",
        intro=_snapshot_intro(snapshot) + " Linking records this NZBN on the company you choose.",
    )


def unmatched_create(request, nzbn):
    """Create a company from the snapshot. The details are pre-filled for you to check."""
    snapshot = _unmatched(request, nzbn)
    status = register.REGISTER_STATUSES.get(snapshot.entity_status.strip().lower())
    initial = {
        "name": snapshot.legal_name,
        "company_number": snapshot.company_number,
        "nzbn": snapshot.nzbn,
        "status": status or Entity.Status.REGISTERED,
        "incorporation_date": snapshot.registration_date,
        "annual_return_month": snapshot.annual_return_month,
    }
    form = EntityForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["nzbn"] != snapshot.nzbn:
            form.add_error("nzbn", "The NZBN must stay the same as the snapshot's.")
        else:
            checked = timezone.localtime(snapshot.checked_at).strftime("%d/%m/%Y")
            with transaction.atomic():
                entity = save_new(
                    request.user,
                    form.save(commit=False),
                    reason=f"Created from the register snapshot checked {checked}.",
                )
                if entity.annual_return_month:
                    _record_month_change(
                        entity, None, "Recorded when the company was added.", request.user
                    )
            messages.success(
                request, "Company added. Add its addresses, officers and shareholdings next."
            )
            return redirect("company-detail", pk=entity.pk)
    return _form_page(
        request,
        form,
        "Create a company from a register snapshot",
        cancel_url="/register/",
        intro=_snapshot_intro(snapshot)
        + " Check the details below, choose the office, then save. The register doesn't "
        "supply addresses with dates, officers or shareholdings yet, so add those afterwards.",
    )


def unmatched_ignore(request, nzbn):
    snapshot = _unmatched(request, nzbn)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        save_new(
            request.user,
            IgnoredRegisterCompany(
                nzbn=snapshot.nzbn,
                legal_name=snapshot.legal_name,
                reason=form.cleaned_data["reason"],
                ignored_by=request.user,
            ),
            reason=form.cleaned_data["reason"],
        )
        messages.success(request, "Ignored. Its snapshots are still stored.")
        return redirect("register-overview")
    return _form_page(
        request,
        form,
        "Ignore a register snapshot",
        cancel_url="/register/",
        intro=_snapshot_intro(snapshot)
        + " Ignoring takes it off the unmatched list. Snapshots for it are still stored, "
        "and you can stop ignoring it later.",
    )


def ignored_end(request, ignored_pk):
    _require(access.can_resolve_register_mismatches(request.user))
    ignored = get_object_or_404(IgnoredRegisterCompany, pk=ignored_pk, ended_on__isnull=True)
    form = EndForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ignored.ended_on = form.cleaned_data["date"]
        ignored.end_reason = form.cleaned_data["reason"]
        end_record(request.user, ignored, ignored.end_reason)
        messages.success(request, "No longer ignored. It is back on the unmatched list.")
        return redirect("register-overview")
    return _form_page(
        request,
        form,
        f"Stop ignoring {ignored.legal_name or ignored.nzbn}",
        cancel_url="/register/",
    )
