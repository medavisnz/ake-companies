"""Sign-in, roles assigned in the app, and the first Administrator."""

import os
import subprocess
import sys

from django.core.management import call_command

from accounts.models import Role, RoleAssignment, User
from audit.models import AuditLog
from registry.models import MONTHS_TO_CHECK, Entity

from .conftest import make_user


def test_development_sign_in_only_for_seeded_users(client, db):
    seeded = User.objects.create(username="dev.x", is_dev_user=True)
    RoleAssignment.objects.create(user=seeded, role=Role.READ_ONLY)
    real = make_user("real", Role.ADMINISTRATOR)
    assert "dev.x" in client.get("/sign-in/").content.decode()
    assert client.post("/sign-in/development/", {"user_id": real.pk}).status_code == 404
    assert client.get("/").status_code == 302
    assert client.post("/sign-in/development/", {"user_id": seeded.pk}).status_code == 302
    assert client.get("/").status_code == 200


def test_development_sign_in_is_refused_when_switched_off(client, db, settings):
    seeded = User.objects.create(username="dev.x", is_dev_user=True)
    settings.DEV_LOGIN_ENABLED = False
    assert client.post("/sign-in/development/", {"user_id": seeded.pk}).status_code == 403
    assert "Development sign-in" not in client.get("/sign-in/").content.decode()


def run_check(**env):
    base = {**os.environ, "DJANGO_SECRET_KEY": "x", "ENTRA_ENABLED": "false"}
    return subprocess.run(
        [sys.executable, "manage.py", "check"], env={**base, **env}, capture_output=True, text=True
    )


def test_app_refuses_to_start_in_production_with_development_sign_in():
    result = run_check(APP_ENVIRONMENT="production", DEV_LOGIN_ENABLED="true", DJANGO_DEBUG="false")
    assert result.returncode != 0
    assert "DEV_LOGIN_ENABLED" in result.stderr
    ok = run_check(APP_ENVIRONMENT="production", DEV_LOGIN_ENABLED="false", DJANGO_DEBUG="false")
    assert ok.returncode == 0, ok.stderr


def test_entra_sign_in_is_wired_up_behind_configuration():
    missing = run_check(ENTRA_ENABLED="true")
    assert missing.returncode != 0 and "ENTRA_TENANT_ID" in missing.stderr
    configured = run_check(
        ENTRA_ENABLED="true",
        ENTRA_TENANT_ID="00000000-0000-0000-0000-000000000000",
        ENTRA_CLIENT_ID="made-up-client-id",
        ENTRA_CLIENT_SECRET="made-up-not-a-secret",
    )
    assert configured.returncode == 0, configured.stderr


def test_entra_backend_creates_a_person_with_no_role(db, settings):
    from accounts.entra import EntraBackend

    backend = EntraBackend.__new__(EntraBackend)
    claims = {"email": "New.Person@Example.Invalid", "given_name": "New", "family_name": "Person"}
    assert backend.verify_claims(claims)
    assert not backend.verify_claims({"sub": "abc"})
    user = backend.create_user(claims)
    assert user.email == "new.person@example.invalid"
    assert not user.has_usable_password()
    assert user.active_roles() == frozenset()
    assert list(backend.filter_users_by_claims(claims)) == [user]


def test_first_administrator_is_named_in_configuration(client, db, settings):
    settings.FIRST_ADMIN_EMAIL = "first.admin@example.invalid"
    first = User.objects.create(username="first", email="First.Admin@example.invalid")
    other = User.objects.create(username="other", email="other@example.invalid")
    client.force_login(other)
    assert other.active_roles() == frozenset()
    client.force_login(first)
    assert first.active_roles() == {Role.ADMINISTRATOR}
    entry = AuditLog.objects.get(action="role_granted")
    assert entry.after == {"Role": "Administrator"}
    assert "FIRST_ADMIN_EMAIL" in entry.reason
    assert client.get("/users/").status_code == 200


def test_administrator_gives_and_removes_roles_and_both_are_audited(login, users):
    client = login(Role.ADMINISTRATOR)
    target = users["norole"]
    url = f"/users/{target.pk}/"
    for role in ("read_only", "client_manager"):  # one person can hold several roles
        assert client.post(url, {"action": "grant", "role": role}).status_code == 302
    target.clear_role_cache()
    assert target.active_roles() == {Role.READ_ONLY, Role.CLIENT_MANAGER}
    assignment = target.role_assignments.get(role="read_only")
    # Removing a role needs a reason.
    client.post(url, {"action": "end", "assignment_id": assignment.pk, "reason": ""})
    assignment.refresh_from_db()
    assert assignment.ended_at is None
    client.post(url, {"action": "end", "assignment_id": assignment.pk, "reason": "Left the team"})
    assignment.refresh_from_db()
    assert assignment.ended_at is not None and assignment.end_reason == "Left the team"
    assert target.role_assignments.count() == 2  # ended, not deleted
    actions = list(
        AuditLog.objects.filter(object_type="user", object_id=target.pk)
        .order_by("id")
        .values_list("action", "actor__username")
    )
    assert actions == [
        ("role_granted", "administrator"),
        ("role_granted", "administrator"),
        ("role_ended", "administrator"),
    ]


def test_switching_off_sign_in_keeps_the_user(login, users, client):
    admin_client = login(Role.ADMINISTRATOR)
    target = users[Role.READ_ONLY]
    admin_client.post(f"/users/{target.pk}/", {"action": "deactivate", "reason": "Left Ake"})
    target.refresh_from_db()
    assert not target.is_active
    assert User.objects.filter(pk=target.pk).exists()
    # An administrator can't lock themselves out.
    me = users[Role.ADMINISTRATOR]
    admin_client.post(f"/users/{me.pk}/", {"action": "deactivate", "reason": "Oops"})
    me.refresh_from_db()
    assert me.is_active


def test_seed_command(db):
    call_command("seed_demo")
    call_command("seed_demo")  # safe to run twice
    companies = Entity.objects.prefetch_related("roles")
    assert companies.count() == 20
    mixes = {
        "".join(sorted(r.role for r in c.roles.all() if r.end_date is None)) for c in companies
    }
    assert mixes == {"", "A", "B", "C", "AB", "AC", "BC", "ABC"}
    assert {c.office for c in companies} == {"whakatane", "krea"}
    months = {c.annual_return_month for c in companies}
    assert months == set(range(2, 12))  # February to November only
    assert not months & MONTHS_TO_CHECK
    assert companies.filter(client_manager__isnull=True).exists()
    seeded = User.objects.filter(is_dev_user=True)
    held = set(RoleAssignment.objects.filter(user__in=seeded).values_list("role", flat=True))
    assert held == set(Role.values)  # one test user per role
    assert seeded.filter(role_assignments__isnull=True).count() == 1  # and one with no role
    assert all(u.email.endswith("@example.invalid") for u in seeded)
