import datetime

import pytest
from django.core.cache import cache

from accounts.models import Role, RoleAssignment, User
from audit.services import save_new
from registry.models import Address, Entity, EntityRole, Officer, Person

# Made-up restricted values. Tests check these never leak to the wrong role or into logs.
SECRET_ADDRESS = "42 Hidden Made-up Crescent"
SECRET_IDENTITY = "Made-up passport ZZ998877"
SECRET_DOB = datetime.date(1971, 3, 9)
SECRET_STRINGS = [SECRET_ADDRESS, SECRET_IDENTITY, "09/03/1971", "1971-03-09", "ZZ998877"]

TEST_SECRET = "made-up-test-secret-not-a-real-one"

ALL_ROLES = [r.value for r in Role]
EDITORS = {Role.ADMINISTRATOR.value, Role.COMPANY_SECRETARIAL.value}
RESTRICTED_VIEWERS = EDITORS | {Role.AML_OFFICER.value}


@pytest.fixture(autouse=True)
def standard_settings(settings):
    """The same switches for every test, whatever the machine's environment says."""
    settings.DEV_LOGIN_ENABLED = True
    settings.FIRST_ADMIN_EMAIL = ""
    settings.CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES = False
    settings.N8N_SHARED_SECRET = TEST_SECRET
    settings.FILING_SIMULATION_ENABLED = False
    settings.API_RATE_LIMIT_PER_MINUTE = 600
    settings.API_FAILED_ATTEMPTS_PER_MINUTE = 10
    cache.clear()


def make_user(name, *roles):
    user = User.objects.create(username=name, email=f"{name}@example.invalid", first_name=name)
    for role in roles:
        RoleAssignment.objects.create(user=user, role=role)
    return user


@pytest.fixture
def users(db):
    """One user per role, plus a second client manager and a user with no role."""
    made = {role: make_user(role, role) for role in ALL_ROLES}
    made["other_manager"] = make_user("other_manager", Role.CLIENT_MANAGER)
    made["norole"] = make_user("norole")
    return made


@pytest.fixture
def company(users):
    entity = save_new(
        None,
        Entity(
            name="Kōwhai Test Holdings Limited",
            company_number="9000001",
            nzbn="9429000000017",
            annual_return_month=5,
            office=Entity.Office.WHAKATANE,
            client_manager=users[Role.CLIENT_MANAGER],
            incorporation_date=datetime.date(2020, 2, 14),
        ),
    )
    save_new(None, EntityRole(entity=entity, role="A", start_date=datetime.date(2021, 1, 1)))
    save_new(
        None,
        Address(
            entity=entity,
            address_type=Address.AddressType.REGISTERED_OFFICE,
            address="1 Sample Street, Testville 0000",
            is_ake_address=True,
            effective_from=datetime.date(2021, 1, 1),
        ),
    )
    return entity


@pytest.fixture
def person(company):
    someone = save_new(
        None,
        Person(
            full_name="Tester Madeup Director",
            date_of_birth=SECRET_DOB,
            residential_address=SECRET_ADDRESS,
            identity_details=SECRET_IDENTITY,
        ),
    )
    save_new(None, Officer(entity=company, person=someone, appointed_on=datetime.date(2021, 1, 1)))
    return someone


@pytest.fixture
def login(client, users):
    def _login(role):
        client.force_login(users[role])
        return client

    return _login
