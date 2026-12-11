"""Permissions are enforced on the server. Each role sees and does only what it is allowed."""

import pytest
from django.urls import reverse

from accounts.models import Role

from .conftest import ALL_ROLES, EDITORS, RESTRICTED_VIEWERS, SECRET_STRINGS

OPEN_ANY_COMPANY = EDITORS | {Role.APPROVER.value, Role.AML_OFFICER.value}
AUDIT_VIEWERS = OPEN_ANY_COMPANY


def test_anonymous_visitor_is_sent_to_sign_in(client, company):
    for url in ["/", f"/companies/{company.pk}/", "/audit-log/", "/users/", "/people/"]:
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith("/sign-in/")


def test_person_with_no_role_sees_nothing(login, company, person):
    client = login("norole")
    for url in ["/", f"/companies/{company.pk}/", "/audit-log/", "/users/", "/people/"]:
        response = client.get(url)
        assert response.status_code == 403
        assert company.name not in response.content.decode()


@pytest.mark.parametrize("role", ALL_ROLES)
def test_every_role_sees_the_company_list(login, company, role):
    response = login(role).get("/")
    assert response.status_code == 200
    assert company.name in response.content.decode()


@pytest.mark.parametrize("role", ALL_ROLES)
def test_who_can_open_a_company_page(login, company, role):
    response = login(role).get(f"/companies/{company.pk}/")
    # The client manager fixture manages this company, so they can open it too.
    allowed = role in OPEN_ANY_COMPANY or role == Role.CLIENT_MANAGER
    assert response.status_code == (200 if allowed else 403)


def test_client_manager_cannot_open_another_managers_company(login, company):
    assert login("other_manager").get(f"/companies/{company.pk}/").status_code == 403
    # ...but still sees it in the list, without a link to the page.
    body = login("other_manager").get("/").content.decode()
    assert company.name in body
    assert f'href="/companies/{company.pk}/"' not in body


def test_client_manager_rule_can_be_loosened_by_one_setting(login, company, settings):
    settings.CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES = True
    assert login("other_manager").get(f"/companies/{company.pk}/").status_code == 200
    # Loosening it never lets a client manager edit.
    assert login("other_manager").get(f"/companies/{company.pk}/edit/").status_code == 403


def edit_urls(company, person):
    role = company.roles.first()
    address = company.addresses.first()
    officer = company.officers.first()
    c = f"/companies/{company.pk}"
    return [
        "/companies/add/",
        f"{c}/edit/",
        f"{c}/archive/",
        f"{c}/role/add/",
        f"{c}/role/{role.pk}/edit/",
        f"{c}/role/{role.pk}/end/",
        f"{c}/address/add/",
        f"{c}/address/{address.pk}/edit/",
        f"{c}/address/{address.pk}/end/",
        f"{c}/officer/add/",
        f"{c}/officer/{officer.pk}/edit/",
        f"{c}/officer/{officer.pk}/end/",
        f"{c}/share-class/add/",
        f"{c}/holding/add/",
        f"{c}/share-ledger/add/",
        "/people/add/",
        f"/people/{person.pk}/edit/",
        f"/people/{person.pk}/archive/",
    ]


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_administrator_and_company_secretarial_can_create_or_edit(
    login, company, person, role
):
    client = login(role)
    for url in edit_urls(company, person):
        expected = 200 if role in EDITORS else 403
        assert client.get(url).status_code == expected, url
        if role not in EDITORS:
            # A hand-made POST is refused too, not just the page hidden.
            assert client.post(url, {"name": "Changed"}).status_code == 403, url
    company.refresh_from_db()
    assert company.name == "Kōwhai Test Holdings Limited"


@pytest.mark.parametrize("role", ALL_ROLES)
def test_people_pages_only_for_roles_that_may_see_restricted_information(login, person, role):
    client = login(role)
    expected = 200 if role in RESTRICTED_VIEWERS else 403
    assert client.get("/people/").status_code == expected
    response = client.get(f"/people/{person.pk}/")
    assert response.status_code == expected
    body = response.content.decode()
    if role in RESTRICTED_VIEWERS:
        assert "42 Hidden Made-up Crescent" in body
    else:
        assert not any(secret in body for secret in SECRET_STRINGS)


@pytest.mark.parametrize("role", ALL_ROLES)
def test_restricted_information_is_on_no_other_page(login, company, person, role):
    client = login(role)
    for url in ["/", f"/companies/{company.pk}/", "/audit-log/", "/users/"]:
        body = client.get(url).content.decode()
        assert not any(secret in body for secret in SECRET_STRINGS), (role, url)


@pytest.mark.parametrize("role", ALL_ROLES)
def test_who_can_view_the_audit_log(login, company, role):
    expected = 200 if role in AUDIT_VIEWERS else 403
    assert login(role).get(reverse("audit-log")).status_code == expected


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_administrators_manage_users_and_roles(login, users, role):
    client = login(role)
    expected = 200 if role == Role.ADMINISTRATOR else 403
    assert client.get("/users/").status_code == expected
    target = users["norole"]
    assert client.get(f"/users/{target.pk}/").status_code == expected
    response = client.post(f"/users/{target.pk}/", {"action": "grant", "role": "administrator"})
    if role != Role.ADMINISTRATOR:
        assert response.status_code == 403
        assert not target.role_assignments.exists()
