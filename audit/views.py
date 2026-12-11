import datetime

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render

from accounts import access
from accounts.models import User
from registry.models import Entity

from .models import ACTIONS, AuditLog


def _parse_date(value):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def audit_log(request):
    """View and filter the audit log. There is no way to change or remove entries."""
    if not access.can_view_audit_log(request.user):
        raise PermissionDenied
    entries = AuditLog.objects.select_related("entity")
    params = request.GET
    if params.get("company", "").isdigit():
        entries = entries.filter(entity_id=params["company"])
    if params.get("user", "").isdigit():
        entries = entries.filter(actor_id=params["user"])
    if params.get("action") in dict(ACTIONS):
        entries = entries.filter(action=params["action"])
    if params.get("type"):
        entries = entries.filter(object_type=params["type"])
    date_from, date_to = _parse_date(params.get("from")), _parse_date(params.get("to"))
    if date_from:
        entries = entries.filter(at__date__gte=date_from)
    if date_to:
        entries = entries.filter(at__date__lte=date_to)
    if params.get("q"):
        entries = entries.filter(object_label__icontains=params["q"].strip())
    page = Paginator(entries, 50).get_page(params.get("page"))
    query = params.copy()
    query.pop("page", None)
    types = (
        AuditLog.objects.order_by("object_type").values_list("object_type", flat=True).distinct()
    )
    return render(
        request,
        "audit/audit_log.html",
        {
            "page": page,
            "companies": Entity.objects.order_by("name"),
            "users": User.objects.order_by("first_name", "last_name"),
            "actions": ACTIONS,
            "types": types,
            "params": params,
            "querystring": query.urlencode(),
        },
    )
