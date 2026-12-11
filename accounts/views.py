from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from audit.models import AuditLog

from . import access
from .forms import GrantRoleForm, ReasonForm
from .models import RoleAssignment, User
from .services import end_role, grant_role, set_user_active


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


def sign_in(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)
    dev_users = []
    if settings.DEV_LOGIN_ENABLED:
        dev_users = User.objects.filter(is_dev_user=True, is_active=True).order_by("id")
    return render(
        request,
        "accounts/sign_in.html",
        {
            "entra_enabled": settings.ENTRA_ENABLED,
            "dev_login_enabled": settings.DEV_LOGIN_ENABLED,
            "dev_users": dev_users,
            "next": request.GET.get("next", ""),
        },
    )


@require_POST
def dev_sign_in(request):
    """Development only: sign in as a seeded test user without a password."""
    if not settings.DEV_LOGIN_ENABLED or settings.IS_PRODUCTION:
        raise PermissionDenied
    user = get_object_or_404(User, pk=request.POST.get("user_id"), is_dev_user=True, is_active=True)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect(settings.LOGIN_REDIRECT_URL)


@require_POST
def sign_out(request):
    logout(request)
    return redirect("login")


def _require_admin(request):
    if not access.can_manage_users(request.user):
        raise PermissionDenied


def user_list(request):
    _require_admin(request)
    users = User.objects.prefetch_related("role_assignments").order_by(
        "-is_active", "first_name", "last_name", "username"
    )
    rows = [
        {
            "user": user,
            "roles": [a for a in user.role_assignments.all() if a.ended_at is None],
        }
        for user in users
    ]
    return render(request, "accounts/user_list.html", {"rows": rows})


def user_detail(request, pk):
    _require_admin(request)
    person = get_object_or_404(User, pk=pk)
    grant_form = GrantRoleForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "grant":
            grant_form = GrantRoleForm(request.POST)
            if grant_form.is_valid():
                grant_role(
                    person,
                    grant_form.cleaned_data["role"],
                    actor=request.user,
                    reason=grant_form.cleaned_data["reason"],
                )
                messages.success(request, "Role given.")
                return redirect("user-detail", pk=person.pk)
        elif action in {"end", "deactivate", "reactivate"}:
            reason_form = ReasonForm(request.POST)
            if not reason_form.is_valid():
                messages.error(request, "A reason is needed.")
                return redirect("user-detail", pk=person.pk)
            reason = reason_form.cleaned_data["reason"]
            if action == "end":
                assignment = get_object_or_404(
                    RoleAssignment, pk=request.POST.get("assignment_id"), user=person
                )
                end_role(assignment, actor=request.user, reason=reason)
                messages.success(request, "Role removed.")
            elif person == request.user:
                messages.error(request, "You can't switch off your own sign-in.")
            else:
                set_user_active(person, action == "reactivate", request.user, reason)
                messages.success(request, "Saved.")
            return redirect("user-detail", pk=person.pk)
    assignments = person.role_assignments.select_related("granted_by", "ended_by").order_by(
        "ended_at", "role"
    )
    history = AuditLog.objects.filter(object_type="user", object_id=person.pk)[:50]
    return render(
        request,
        "accounts/user_detail.html",
        {
            "person": person,
            "current": [a for a in assignments if a.ended_at is None],
            "past": [a for a in assignments if a.ended_at is not None],
            "grant_form": grant_form,
            "history": history,
        },
    )
