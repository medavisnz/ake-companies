"""Who can see and do what. Every view checks these on the server.

To change a rule, change it here; the pages and the tests both read from this file.
"""

from django.conf import settings

from .models import Role

EDIT_ROLES = {Role.ADMINISTRATOR, Role.COMPANY_SECRETARIAL}
RESTRICTED_INFO_ROLES = {Role.ADMINISTRATOR, Role.COMPANY_SECRETARIAL, Role.AML_OFFICER}
# Roles that can open any company page.
ALL_COMPANY_PAGE_ROLES = {
    Role.ADMINISTRATOR,
    Role.COMPANY_SECRETARIAL,
    Role.APPROVER,
    Role.AML_OFFICER,
}
AUDIT_LOG_ROLES = {
    Role.ADMINISTRATOR,
    Role.COMPANY_SECRETARIAL,
    Role.APPROVER,
    Role.AML_OFFICER,
}


def roles_of(user):
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return frozenset()
    return user.active_roles()


def has_any_role(user):
    return bool(roles_of(user))


def can_view_company_list(user):
    """Every role sees the full company list and due dates."""
    return has_any_role(user)


def can_open_any_company(user):
    roles = roles_of(user)
    if roles & ALL_COMPANY_PAGE_ROLES:
        return True
    return bool(settings.CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES and Role.CLIENT_MANAGER in roles)


def can_open_company(user, entity):
    """Client managers open only the companies they manage. Read-only sees the list only."""
    if can_open_any_company(user):
        return True
    return Role.CLIENT_MANAGER in roles_of(user) and entity.client_manager_id == user.pk


def can_edit_records(user):
    return bool(roles_of(user) & EDIT_ROLES)


def can_see_restricted_info(user):
    return bool(roles_of(user) & RESTRICTED_INFO_ROLES)


def can_view_audit_log(user):
    return bool(roles_of(user) & AUDIT_LOG_ROLES)


def can_manage_users(user):
    return Role.ADMINISTRATOR in roles_of(user)


def can_resolve_register_mismatches(user):
    """Accept the register's value, say Ake's record is right, deal with unmatched snapshots."""
    return can_edit_records(user)


def can_view_register_overview(user):
    """Everyone who can open at least some company pages. Each sees only those companies."""
    roles = roles_of(user)
    return bool(roles & (ALL_COMPANY_PAGE_ROLES | {Role.CLIENT_MANAGER}))


# --- annual returns (stage 3) ---------------------------------------------------


def can_view_due_list(user):
    """Every role sees the due list. Company links work only where the person can open the page."""
    return has_any_role(user)


def can_prepare_filings(user):
    """Start a return, track the pack, record a lodgement, ask for filing."""
    return can_edit_records(user)


def can_record_client_confirmation(user, entity):
    """Administrator, Company secretarial, or the company's own client manager."""
    if can_edit_records(user):
        return True
    return Role.CLIENT_MANAGER in roles_of(user) and entity.client_manager_id == user.pk


def can_approve_filings(user):
    """The Approver role only during the pilot. Holding Administrator is not enough."""
    return Role.APPROVER in roles_of(user)


def can_change_settings(user):
    return Role.ADMINISTRATOR in roles_of(user)
