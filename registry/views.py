import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Max, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from accounts import access
from accounts.models import Role, User
from audit.models import AuditLog
from audit.services import end_record, record, save_changes, save_new

from . import register
from .forms import (
    CHILD_FORMS,
    EndForm,
    EntityForm,
    HoldingForm,
    PersonForm,
    ShareTransactionForm,
)
from .models import (
    MONTHS,
    Address,
    AnnualReturnMonthChange,
    Entity,
    EntityRole,
    Filing,
    Holding,
    HoldingHolder,
    Officer,
    Person,
    ShareClass,
    ShareTransaction,
)
from .returns import next_return

CHILD_MODELS = {
    "role": EntityRole,
    "officer": Officer,
    "address": Address,
    "share-class": ShareClass,
    "holding": Holding,
}


def _require(allowed):
    if not allowed:
        raise PermissionDenied


def _with_last_return(queryset):
    return queryset.annotate(
        last_return_year=Max(
            "filings__period_year",
            filter=Q(
                filings__filing_type=Filing.FilingType.ANNUAL_RETURN,
                filings__status=Filing.Status.LODGED,
            ),
        )
    )


def _current_roles(entity, today):
    return sorted(
        {
            r.role
            for r in entity.roles.all()
            if r.start_date <= today and (r.end_date is None or r.end_date >= today)
        }
    )


# --- company list --------------------------------------------------------------

SORTS = {
    "name": lambda row: row["entity"].name.lower(),
    "number": lambda row: row["entity"].company_number.zfill(12),
    "nzbn": lambda row: row["entity"].nzbn,
    "status": lambda row: row["entity"].get_status_display(),
    "office": lambda row: row["entity"].get_office_display(),
    "manager": lambda row: str(row["entity"].client_manager or "").lower(),
    "roles": lambda row: "".join(row["roles"]),
    "month": lambda row: row["entity"].annual_return_month or 99,
    "due": lambda row: row["next"].due if row["next"] else datetime.date.max,
}


def company_list(request):
    user = request.user
    _require(access.can_view_company_list(user))
    params = request.GET
    today = timezone.localdate()

    entities = _with_last_return(
        Entity.objects.select_related("client_manager").prefetch_related("roles")
    )
    show = params.get("show", "active")
    if show == "active":
        entities = entities.filter(archived_on__isnull=True)
    elif show == "archived":
        entities = entities.filter(archived_on__isnull=False)
    q = params.get("q", "").strip()
    if q:
        entities = entities.filter(
            Q(name__icontains=q) | Q(company_number__icontains=q) | Q(nzbn__icontains=q)
        )
    if params.get("month", "").isdigit():
        entities = entities.filter(annual_return_month=int(params["month"]))
    if params.get("office") in Entity.Office.values:
        entities = entities.filter(office=params["office"])
    if params.get("status") in Entity.Status.values:
        entities = entities.filter(status=params["status"])
    manager = params.get("manager", "")
    if manager == "none":
        entities = entities.filter(client_manager__isnull=True)
    elif manager.isdigit():
        entities = entities.filter(client_manager_id=int(manager))

    open_any = access.can_open_any_company(user)
    rows = []
    for entity in entities:
        roles = _current_roles(entity, today)
        rows.append(
            {
                "entity": entity,
                "roles": roles,
                "next": next_return(entity, entity.last_return_year, today),
                "can_open": open_any or access.can_open_company(user, entity),
            }
        )
    role = params.get("role", "")
    if role in EntityRole.RoleType.values:
        rows = [row for row in rows if role in row["roles"]]
    elif role == "none":
        rows = [row for row in rows if not row["roles"]]
    if params.get("due") == "overdue":
        rows = [row for row in rows if row["next"] and row["next"].overdue]

    sort = params.get("sort") if params.get("sort") in SORTS else "name"
    descending = params.get("dir") == "desc"
    rows.sort(key=lambda row: row["entity"].name.lower())
    rows.sort(key=SORTS[sort], reverse=descending)

    page = Paginator(rows, 50).get_page(params.get("page"))
    base = params.copy()
    base.pop("page", None)
    sort_query = base.copy()
    sort_query.pop("sort", None)
    sort_query.pop("dir", None)
    return render(
        request,
        "registry/company_list.html",
        {
            "page": page,
            "total": len(rows),
            "params": params,
            "months": MONTHS,
            "offices": Entity.Office.choices,
            "statuses": Entity.Status.choices,
            "role_types": EntityRole.RoleType.choices,
            "managers": User.objects.filter(
                Q(managed_entities__isnull=False)
                | Q(
                    role_assignments__role=Role.CLIENT_MANAGER,
                    role_assignments__ended_at__isnull=True,
                )
            ).distinct(),
            "sort": sort,
            "descending": descending,
            "sort_query": sort_query.urlencode(),
            "querystring": base.urlencode(),
            "columns": [
                ("name", "Name"),
                ("number", "Company no."),
                ("nzbn", "NZBN"),
                ("status", "Status"),
                ("office", "Office"),
                ("manager", "Client manager"),
                ("roles", "Roles"),
                ("month", "Return month"),
                ("due", "Next return due"),
            ],
        },
    )


# --- company page --------------------------------------------------------------


def _get_entity(request, pk, for_edit=False):
    entity = get_object_or_404(_with_last_return(Entity.objects.all()), pk=pk)
    _require(access.can_open_company(request.user, entity))
    if for_edit:
        _require(access.can_edit_records(request.user))
    return entity


def company_detail(request, pk):
    entity = _get_entity(request, pk)
    today = timezone.localdate()
    holdings = list(
        entity.holdings.select_related("share_class").prefetch_related("holders", "transactions")
    )
    return render(
        request,
        "registry/company_detail.html",
        {
            "entity": entity,
            "next": next_return(entity, entity.last_return_year, today),
            "current_roles": _current_roles(entity, today),
            "roles": entity.roles.all(),
            "officers": entity.officers.select_related("person"),
            "addresses": entity.addresses.all(),
            "share_classes": entity.share_classes.all(),
            "holdings": holdings,
            "total_shares": sum(h.quantity() for h in holdings if h.end_date is None),
            "ledger": entity.share_transactions.select_related(
                "holding__share_class", "recorded_by"
            ).prefetch_related("holding__holders"),
            "month_changes": entity.month_changes.select_related("recorded_by"),
            "register": _register_summary(entity),
            "returns": [f for f in entity.filings.all() if f.filing_type == "annual_return"],
            "can_start_return": _can_start_return(request.user, entity, today),
            "open_events": entity.events.filter(status="open"),
            "history": AuditLog.objects.filter(entity=entity)[:200],
        },
    )


def _can_start_return(user, entity, today):
    """The year a new return can be started for, or None."""
    if not access.can_prepare_filings(user):
        return None
    upcoming = next_return(entity, entity.last_return_year, today)
    if upcoming is None:
        return None
    started = entity.filings.filter(filing_type="annual_return", period_year=upcoming.year).exclude(
        status="cancelled"
    )
    return None if started.exists() else upcoming.year


def _register_summary(entity):
    snapshot, sections, overall = register.check(entity)
    return {"snapshot": snapshot, "sections": sections, "overall": overall}


def _form_page(request, form, title, entity=None, cancel_url=None, intro=""):
    return render(
        request,
        "registry/form.html",
        {"form": form, "title": title, "entity": entity, "cancel_url": cancel_url, "intro": intro},
    )


def _record_month_change(entity, previous, reason, user):
    AnnualReturnMonthChange.objects.create(
        entity=entity,
        previous_month=previous,
        new_month=entity.annual_return_month,
        reason=reason,
        recorded_by=user,
    )


def company_create(request):
    _require(access.can_edit_records(request.user))
    form = EntityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            entity = save_new(request.user, form.save(commit=False))
            if entity.annual_return_month:
                _record_month_change(
                    entity, None, "Recorded when the company was added.", request.user
                )
        messages.success(request, "Company added.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(request, form, "Add a company", cancel_url="/")


def company_edit(request, pk):
    entity = _get_entity(request, pk, for_edit=True)
    form = EntityForm(request.POST or None, instance=entity)
    if request.method == "POST" and form.is_valid():
        reason = form.cleaned_data.get("month_change_reason", "")
        with transaction.atomic():
            changed_month = form.month_changed()
            save_changes(
                request.user, form.save(commit=False), reason=reason if changed_month else ""
            )
            if changed_month:
                _record_month_change(entity, form.original_month, reason, request.user)
        messages.success(request, "Saved.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(request, form, f"Edit {entity.name}", entity)


def company_archive(request, pk):
    entity = _get_entity(request, pk, for_edit=True)
    if entity.is_archived:
        raise Http404
    form = EndForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        entity.archived_on = form.cleaned_data["date"]
        entity.archive_reason = form.cleaned_data["reason"]
        end_record(request.user, entity, entity.archive_reason, action="archive")
        messages.success(request, "Company archived.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(
        request,
        form,
        f"Archive {entity.name}",
        entity,
        intro="Archiving takes the company off the working list. Nothing is deleted, "
        "and its records and history stay.",
    )


# --- records that belong to a company -------------------------------------------


def _child(entity, kind, child_pk):
    model = CHILD_MODELS.get(kind)
    if model is None:
        raise Http404
    return get_object_or_404(model, pk=child_pk, entity=entity)


def child_create(request, pk, kind):
    entity = _get_entity(request, pk, for_edit=True)
    form_class = CHILD_FORMS.get(kind)
    if form_class is None:
        raise Http404
    form = form_class(request.POST or None, entity=entity)
    if request.method == "POST" and form.is_valid():
        save_new(request.user, form.save(commit=False))
        messages.success(request, "Added.")
        return redirect("company-detail", pk=entity.pk)
    name = form_class._meta.model._meta.verbose_name
    return _form_page(request, form, f"Add {name}", entity)


def child_edit(request, pk, kind, child_pk):
    entity = _get_entity(request, pk, for_edit=True)
    form_class = CHILD_FORMS.get(kind)
    if form_class is None:
        raise Http404
    obj = _child(entity, kind, child_pk)
    form = form_class(request.POST or None, instance=obj, entity=entity)
    if request.method == "POST" and form.is_valid():
        save_changes(request.user, form.save(commit=False))
        messages.success(request, "Saved.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(request, form, f"Edit {obj._meta.verbose_name}", entity)


def child_end(request, pk, kind, child_pk):
    """End a role, officer, address, share class or holding. Asks for a date and a reason."""
    entity = _get_entity(request, pk, for_edit=True)
    obj = _child(entity, kind, child_pk)
    if getattr(obj, obj.END_DATE_FIELD) is not None:
        raise Http404
    form = EndForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if kind == "holding" and obj.quantity() != 0:
            form.add_error(
                None,
                f"This holding still has {obj.quantity()} shares. Transfer or cancel them first.",
            )
        else:
            setattr(obj, obj.END_DATE_FIELD, form.cleaned_data["date"])
            obj.end_reason = form.cleaned_data["reason"]
            end_record(request.user, obj, obj.end_reason)
            messages.success(request, "Ended.")
            return redirect("company-detail", pk=entity.pk)
    return _form_page(
        request,
        form,
        f"End {obj._meta.verbose_name}: {obj}",
        entity,
        intro="The record is kept and marked as ended. Nothing is deleted.",
    )


def holding_create(request, pk):
    entity = _get_entity(request, pk, for_edit=True)
    form = HoldingForm(request.POST or None, entity=entity)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            holding = form.save(commit=False)
            holding.save()
            for person in data["holders"]:
                HoldingHolder.objects.create(holding=holding, person=person)
            record(
                request.user,
                "create",
                holding,
                {},
                {
                    "Share class": str(holding.share_class),
                    "Holders": holding.holder_names(),
                    "Start date": holding.start_date.strftime("%d/%m/%Y"),
                },
            )
            entry = ShareTransaction(
                entity=entity,
                holding=holding,
                transaction_type=data["opening_type"],
                quantity=data["opening_quantity"],
                transaction_date=holding.start_date,
                recorded_by=request.user,
            )
            save_new(request.user, entry)
        messages.success(request, "Holding added.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(request, form, "Add a shareholding", entity)


def share_transaction_create(request, pk):
    """Add an entry to the share ledger. Entries can't be edited; corrections are new entries."""
    entity = _get_entity(request, pk, for_edit=True)
    form = ShareTransactionForm(request.POST or None, entity=entity)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            entry = form.save(commit=False)
            entry.recorded_by = request.user
            save_new(request.user, entry)
            if entry.transaction_type == ShareTransaction.Type.TRANSFER_OUT:
                save_new(
                    request.user,
                    ShareTransaction(
                        entity=entity,
                        holding=entry.other_holding,
                        other_holding=entry.holding,
                        transaction_type=ShareTransaction.Type.TRANSFER_IN,
                        quantity=entry.quantity,
                        transaction_date=entry.transaction_date,
                        document_link=entry.document_link,
                        notes=entry.notes,
                        recorded_by=request.user,
                    ),
                )
        messages.success(request, "Ledger entry added.")
        return redirect("company-detail", pk=entity.pk)
    return _form_page(
        request,
        form,
        "Add a share ledger entry",
        entity,
        intro="Ledger entries can't be changed or removed once saved. "
        "To fix a mistake, add a correction entry.",
    )


# --- people ----------------------------------------------------------------------


def _require_people_access(request, edit=False):
    """People pages show restricted personal information, so only the three permitted roles."""
    _require(access.can_see_restricted_info(request.user))
    if edit:
        _require(access.can_edit_records(request.user))


def person_list(request):
    _require_people_access(request)
    people = Person.objects.all()
    q = request.GET.get("q", "").strip()
    if q:
        people = people.filter(full_name__icontains=q)
    page = Paginator(people, 50).get_page(request.GET.get("page"))
    return render(request, "registry/person_list.html", {"page": page, "q": q})


def person_detail(request, pk):
    _require_people_access(request)
    person = get_object_or_404(Person, pk=pk)
    return render(
        request,
        "registry/person_detail.html",
        {
            "person": person,
            "appointments": person.appointments.select_related("entity"),
            "holdings": person.holdings.select_related("entity", "share_class"),
            "restricted_history": person.restricted_history.select_related("changed_by"),
            "history": AuditLog.objects.filter(object_type="person", object_id=person.pk)[:100],
        },
    )


def person_create(request):
    _require_people_access(request, edit=True)
    form = PersonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        person = save_new(request.user, form.save(commit=False))
        messages.success(request, "Person added.")
        next_url = request.GET.get("next", "")
        if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect("person-detail", pk=person.pk)
    return _form_page(request, form, "Add a person or corporate holder", cancel_url="/people/")


def person_edit(request, pk):
    _require_people_access(request, edit=True)
    person = get_object_or_404(Person, pk=pk)
    form = PersonForm(request.POST or None, instance=person)
    if request.method == "POST" and form.is_valid():
        save_changes(request.user, form.save(commit=False))
        messages.success(request, "Saved.")
        return redirect("person-detail", pk=person.pk)
    return _form_page(request, form, f"Edit {person}", cancel_url=f"/people/{person.pk}/")


def person_archive(request, pk):
    _require_people_access(request, edit=True)
    person = get_object_or_404(Person, pk=pk, archived_on__isnull=True)
    form = EndForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        person.archived_on = form.cleaned_data["date"]
        person.archive_reason = form.cleaned_data["reason"]
        end_record(request.user, person, person.archive_reason, action="archive")
        messages.success(request, "Person archived.")
        return redirect("person-detail", pk=person.pk)
    return _form_page(
        request,
        form,
        f"Archive {person}",
        cancel_url=f"/people/{person.pk}/",
        intro="The person is kept and marked as archived. Nothing is deleted.",
    )
