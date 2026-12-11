"""The annual return cycle: prepare, client confirms, named approval, lodge.

Rules (from Matt, stage 3):
* the approver must hold the Approver role and can't be the person who prepared the filing;
* no approval while the company has an unresolved register mismatch;
* an approval lapses if the company's details change afterwards;
* until the n8n filing workflow exists, returns are filed by hand on the
  Companies Office website and recorded here as lodged manually;
* a return filed by someone else is recorded as "filed outside Ake";
* this app never files anything. "Request filing" refuses unless the
  development-only simulation is on.
"""

import hashlib
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts import access

from . import register
from .models import AppSetting, Entity, Filing, Officer


class FilingRuleError(Exception):
    """The step isn't allowed. The message is safe to show on screen."""


NOT_SET_UP = (
    "The filing connection isn't set up. File the return on the Companies Office website, "
    "then record it here as lodged manually."
)


# --- the fee setting ----------------------------------------------------------------


def annual_return_fee():
    """The fee an Administrator has set, or None if it hasn't been set."""
    setting = AppSetting.objects.filter(key=AppSetting.ANNUAL_RETURN_FEE).first()
    try:
        return Decimal(setting.value) if setting and setting.value else None
    except InvalidOperation:
        return None


# --- has the company changed since approval? ------------------------------------------


def details_fingerprint(entity):
    """A fingerprint of what an annual return confirms about a company.

    If any of it changes, the fingerprint changes. Only the fingerprint is
    stored; it can't be turned back into the details.
    """
    today = timezone.localdate()
    officers = [
        (o.person_id, o.person.full_name, o.person.residential_address, str(o.appointed_on))
        for o in entity.officers.select_related("person").order_by("id")
        if o.appointed_on <= today and (o.ceased_on is None or o.ceased_on >= today)
    ]
    holdings = [
        (
            h.id,
            h.share_class_id,
            sorted((p.id, p.full_name) for p in h.holders.all()),
            h.quantity(),
        )
        for h in entity.holdings.prefetch_related("holders", "transactions").order_by("id")
        if h.end_date is None
    ]
    addresses = [
        (a.address_type, a.address)
        for a in entity.addresses.order_by("id")
        if a.effective_from <= today and (a.effective_to is None or a.effective_to >= today)
    ]
    details = {
        "name": entity.name,
        "company_number": entity.company_number,
        "nzbn": entity.nzbn,
        "status": entity.status,
        "incorporation_date": str(entity.incorporation_date),
        "annual_return_month": entity.annual_return_month,
        "officers": officers,
        "holdings": holdings,
        "addresses": addresses,
    }
    return hashlib.sha256(json.dumps(details, sort_keys=True, default=str).encode()).hexdigest()


def _lapse(filing, why):
    from audit.services import save_changes

    filing.status = Filing.Status.CONFIRMED
    filing.approver = None
    filing.approved_at = None
    filing.approved_details_fingerprint = ""
    save_changes(None, filing, reason=why, action="approval_lapsed")


def lapse_stale_approvals(entity):
    """Withdraw any approval given before the company's details changed."""
    approved = list(
        Filing.objects.filter(entity=entity, status__in=Filing.HOLDS_APPROVAL).exclude(
            approved_details_fingerprint=""
        )
    )
    if not approved:
        return 0
    current = details_fingerprint(entity)
    lapsed = 0
    for filing in approved:
        if filing.approved_details_fingerprint != current:
            _lapse(
                filing,
                "The company's details changed after the approval was given, so the "
                "approval no longer stands. It needs approving again.",
            )
            lapsed += 1
    return lapsed


# Changes to these never alter a company's details, so they can't lapse an approval.
_IGNORED_FOR_LAPSE = {
    "filing",
    "annualreturnreminder",
    "appsetting",
    "event",
    "ignoredregistercompany",
    "user",
    "roleassignment",
}


def after_audited_change(entry, obj):
    """Called by the audit service after every recorded change."""
    if entry.object_type in _IGNORED_FOR_LAPSE:
        return
    if not Filing.objects.filter(status__in=Filing.HOLDS_APPROVAL).exists():
        return
    if entry.object_type == "person":
        entities = Entity.objects.filter(
            pk__in=set(Officer.objects.filter(person=obj).values_list("entity_id", flat=True))
            | set(obj.holdings.values_list("entity_id", flat=True))
        )
    else:
        entities = [entry.entity] if entry.entity_id else []
    for entity in entities:
        lapse_stale_approvals(entity)


# --- steps ------------------------------------------------------------------------------


def _audited(user, filing, action, reason=""):
    from audit.services import save_changes

    return save_changes(user, filing, reason=reason, action=action)


def open_return(entity, year):
    return (
        Filing.objects.filter(
            entity=entity, filing_type=Filing.FilingType.ANNUAL_RETURN, period_year=year
        )
        .exclude(status=Filing.Status.CANCELLED)
        .first()
    )


def start_return(user, entity, year):
    from audit.services import save_new

    if open_return(entity, year):
        raise FilingRuleError(f"There is already a {year} annual return for this company.")
    return save_new(
        user,
        Filing(
            entity=entity,
            filing_type=Filing.FilingType.ANNUAL_RETURN,
            period_year=year,
            prepared_by=user,
        ),
    )


def _must_be_before_approval(filing):
    if filing.status not in (Filing.Status.DRAFT, Filing.Status.AWAITING_CLIENT):
        raise FilingRuleError("This filing is past that step.")


def set_pack_status(user, filing, pack_status):
    if filing.is_finished:
        raise FilingRuleError("This filing is finished and can't be changed.")
    filing.pack_status = pack_status
    if pack_status == Filing.PackStatus.SENT and filing.status == Filing.Status.DRAFT:
        filing.status = Filing.Status.AWAITING_CLIENT
    return _audited(user, filing, "update")


def record_client_confirmation(user, filing, confirmed_on, method, link):
    _must_be_before_approval(filing)
    filing.client_confirmed_on = confirmed_on
    filing.client_confirmation_method = method
    filing.client_confirmation_link = link
    filing.client_confirmed_at = timezone.now()
    filing.client_confirmation_recorded_by = user
    filing.status = Filing.Status.CONFIRMED
    return _audited(user, filing, "client_confirmed")


def approval_blockers(filing, user=None):
    """Reasons this filing can't be approved right now (by this person, if given)."""
    reasons = []
    if filing.status != Filing.Status.CONFIRMED:
        if filing.status in (Filing.Status.DRAFT, Filing.Status.AWAITING_CLIENT):
            reasons.append("The client's confirmation hasn't been recorded yet.")
        else:
            reasons.append("This filing isn't waiting for approval.")
    if register.has_unresolved_mismatch(filing.entity):
        reasons.append(
            "The company has an unresolved mismatch with the register. Resolve it on the "
            "register check first."
        )
    if user is not None:
        if not access.can_approve_filings(user):
            reasons.append("Only a person with the Approver role can approve a filing.")
        elif filing.prepared_by_id == user.pk:
            reasons.append("You prepared this filing, so someone else must approve it.")
    return reasons


@transaction.atomic
def approve(user, filing):
    filing = Filing.objects.select_for_update().get(pk=filing.pk)
    reasons = approval_blockers(filing, user)
    if reasons:
        raise FilingRuleError(" ".join(reasons))
    filing.status = Filing.Status.APPROVED
    filing.approver = user
    filing.approved_at = timezone.now()
    filing.approved_details_fingerprint = details_fingerprint(filing.entity)
    _audited(user, filing, "approved")
    return filing


def _require_current_approval(filing):
    if filing.status not in Filing.HOLDS_APPROVAL or not filing.approver_id:
        raise FilingRuleError("This filing needs a named approval before it is filed.")
    if filing.approved_details_fingerprint != details_fingerprint(filing.entity):
        _lapse(filing, "The company's details changed after the approval was given.")
        raise FilingRuleError(
            "The company's details changed after the approval was given. It needs approving again."
        )


@transaction.atomic
def record_manual_lodgement(user, filing, *, lodged_on, reference, lodged_by, fee, evidence_link):
    """Ake filed it by hand on the Companies Office website. Needs the named approval first."""
    filing = Filing.objects.select_for_update().get(pk=filing.pk)
    _require_current_approval(filing)
    filing.status = Filing.Status.LODGED
    filing.lodgement_method = Filing.LodgementMethod.MANUAL
    filing.lodged_on = lodged_on
    filing.mbie_reference = reference
    filing.lodged_by = lodged_by
    filing.fee = fee
    filing.evidence_link = evidence_link
    filing.lodgement_recorded_by = user
    _audited(user, filing, "lodged")
    return filing


@transaction.atomic
def record_filed_outside_ake(
    user, filing, *, lodged_on, lodged_by_other, reference, fee, evidence_link, note
):
    """Someone else filed it (the client, a lawyer). Ake's approval isn't needed for that."""
    filing = Filing.objects.select_for_update().get(pk=filing.pk)
    if filing.is_finished or filing.status == Filing.Status.FILING_REQUESTED:
        raise FilingRuleError("This filing can't be recorded as filed outside Ake.")
    filing.status = Filing.Status.LODGED
    filing.lodgement_method = Filing.LodgementMethod.OUTSIDE_AKE
    filing.lodged_on = lodged_on
    filing.lodged_by_other = lodged_by_other
    filing.mbie_reference = reference
    filing.fee = fee
    filing.evidence_link = evidence_link
    filing.lodgement_recorded_by = user
    if note:
        filing.notes = f"{filing.notes}\n{note}".strip()
    _audited(user, filing, "lodged", reason=note)
    return filing


def cancel(user, filing, reason):
    if filing.is_finished or filing.status == Filing.Status.FILING_REQUESTED:
        raise FilingRuleError("This filing can't be cancelled.")
    filing.status = Filing.Status.CANCELLED
    filing.cancelled_on = timezone.localdate()
    filing.cancel_reason = reason
    return _audited(user, filing, "cancelled", reason=reason)


# --- the filing connection (a stub) -----------------------------------------------------


def simulation_on():
    return bool(settings.FILING_SIMULATION_ENABLED) and not settings.IS_PRODUCTION


@transaction.atomic
def request_filing(user, filing):
    """Ask the filing connection to file. A STUB: nothing is ever sent from this app.

    Outside the development-only simulation this always refuses. When the n8n
    filing workflow exists, this is the one place that will hand over the
    filing's ID (and nothing personal).
    """
    filing = Filing.objects.select_for_update().get(pk=filing.pk)
    _require_current_approval(filing)
    if not simulation_on():
        raise FilingRuleError(NOT_SET_UP)
    filing.status = Filing.Status.FILING_REQUESTED
    filing.filing_requested_at = timezone.now()
    filing.filing_requested_by = user
    filing.filing_error = ""
    _audited(user, filing, "filing_requested", reason="Development simulation. Nothing was sent.")
    return filing


@transaction.atomic
def apply_filing_result(
    filing,
    *,
    outcome,
    reference="",
    fee=None,
    lodged_at=None,
    error="",
    simulated=False,
    actor=None,
):
    """Record what the filing connection reported. Only for a filing that was requested."""
    filing = Filing.objects.select_for_update().get(pk=filing.pk)
    if filing.status != Filing.Status.FILING_REQUESTED:
        raise FilingRuleError("No filing request is waiting for a result on this filing.")
    if outcome == "lodged":
        if not reference:
            raise FilingRuleError("A lodged result needs the MBIE reference.")
        lodged_at = lodged_at or timezone.now()
        filing.status = Filing.Status.LODGED
        filing.lodgement_method = (
            Filing.LodgementMethod.SIMULATED if simulated else Filing.LodgementMethod.CONNECTION
        )
        filing.lodged_at = lodged_at
        filing.lodged_on = timezone.localtime(lodged_at).date()
        filing.mbie_reference = reference[:100]
        filing.fee = fee
        _audited(actor, filing, "lodged")
    elif outcome == "failed":
        filing.status = Filing.Status.FAILED
        filing.filing_error = (error or "No reason was given.")[:1000]
        _audited(actor, filing, "filing_failed")
    else:
        raise FilingRuleError("outcome must be lodged or failed.")
    return filing
