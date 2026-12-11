"""Next return due, the annual return month history, and the company list."""

import datetime

import pytest
from django.utils import timezone

from accounts.models import Role
from audit.models import AuditLog
from audit.services import save_new
from registry.models import AnnualReturnMonthChange, Entity, EntityRole, Filing
from registry.returns import next_return

TODAY = datetime.date(2026, 12, 11)


def entity(**kwargs):
    defaults = {"name": "Tōtara Test Limited", "annual_return_month": 5, "office": "whakatane"}
    return Entity(**{**defaults, **kwargs})


def test_return_not_yet_due_this_year():
    result = next_return(entity(annual_return_month=12), None, TODAY)
    assert (result.due, result.overdue) == (datetime.date(2026, 12, 31), False)


def test_month_passed_with_no_return_is_overdue_and_not_rolled_forward():
    result = next_return(entity(annual_return_month=5), 2025, TODAY)
    assert (result.due, result.year, result.overdue) == (datetime.date(2026, 5, 31), 2026, True)


def test_once_this_years_return_is_lodged_the_next_is_next_year():
    result = next_return(entity(annual_return_month=5), 2026, TODAY)
    assert (result.due, result.overdue) == (datetime.date(2027, 5, 31), False)


def test_an_earlier_year_never_lodged_shows_as_overdue_not_this_years_date():
    # Last lodged 2023, so 2024 is the earliest return never lodged.
    result = next_return(entity(annual_return_month=12), 2023, TODAY)
    assert (result.year, result.due, result.overdue) == (2024, datetime.date(2024, 12, 31), True)
    # 2024 and 2025 are past due; 2026's isn't due until 31 December.
    assert result.outstanding == 2


def test_outstanding_count_includes_this_year_once_its_month_has_passed():
    result = next_return(entity(annual_return_month=5), 2024, TODAY)
    assert (result.year, result.overdue, result.outstanding) == (2025, True, 2)


def test_with_no_lodged_return_on_record_it_starts_from_this_year():
    result = next_return(entity(annual_return_month=5), None, TODAY)
    assert (result.year, result.overdue, result.outstanding) == (2026, True, 1)


def test_no_return_in_the_year_of_incorporation():
    new = entity(annual_return_month=3, incorporation_date=datetime.date(2026, 2, 3))
    result = next_return(new, None, TODAY)
    assert (result.due, result.overdue) == (datetime.date(2027, 3, 31), False)


def test_february_in_a_leap_year():
    result = next_return(entity(annual_return_month=2), 2027, datetime.date(2027, 6, 1))
    assert result.due == datetime.date(2028, 2, 29)


def test_no_return_for_removed_archived_or_unset():
    assert next_return(entity(status=Entity.Status.REMOVED), None, TODAY) is None
    assert next_return(entity(archived_on=TODAY), None, TODAY) is None
    assert next_return(entity(annual_return_month=None), None, TODAY) is None


def test_list_shows_overdue_until_a_lodged_return_is_recorded(login, company):
    client = login(Role.READ_ONLY)
    today = timezone.localdate()
    year = today.year
    flag = 'badge bad">Overdue'
    company.annual_return_month = 1  # January has always passed or is the current month
    company.save()
    body = client.get("/").content.decode()
    if today.month > 1:
        assert flag in body
        assert company.name in client.get("/?due=overdue").content.decode()
    Filing.objects.create(
        entity=company, filing_type="annual_return", period_year=year, status="lodged"
    )
    body = client.get("/").content.decode()
    assert flag not in body
    assert f"31/01/{year + 1}" in body


def test_december_and_january_are_allowed_but_flagged(login, company):
    client = login(Role.COMPANY_SECRETARIAL)
    assert "Check month" not in client.get("/").content.decode()
    company.annual_return_month = 12
    company.save()
    assert "Check month" in client.get("/").content.decode()
    assert "Check month" in client.get(f"/companies/{company.pk}/").content.decode()


def edit_data(company, **changes):
    data = {
        "name": company.name,
        "entity_type": "company",
        "company_number": company.company_number,
        "nzbn": company.nzbn,
        "status": "registered",
        "office": "whakatane",
        "annual_return_month": "5",
    }
    return {**data, **changes}


def test_changing_the_return_month_needs_a_reason_and_keeps_history(login, users, company):
    client = login(Role.COMPANY_SECRETARIAL)
    url = f"/companies/{company.pk}/edit/"
    assert client.post(url, edit_data(company, annual_return_month="8")).status_code == 200
    company.refresh_from_db()
    assert company.annual_return_month == 5
    response = client.post(
        url,
        edit_data(company, annual_return_month="8", month_change_reason="Changed on the register"),
    )
    assert response.status_code == 302
    change = AnnualReturnMonthChange.objects.get(entity=company)
    assert (change.previous_month, change.new_month) == (5, 8)
    assert change.reason == "Changed on the register"
    assert change.recorded_by == users[Role.COMPANY_SECRETARIAL]
    entry = AuditLog.objects.filter(entity=company, action="update").get()
    assert entry.before["Annual return month"] == "May"
    assert entry.after["Annual return month"] == "August"
    assert "Changed on the register" in client.get(f"/companies/{company.pk}/").content.decode()


def test_month_history_is_append_only(company):
    from .test_audit_and_records import refused

    change = AnnualReturnMonthChange.objects.create(entity=company, new_month=5)
    assert refused(
        "UPDATE registry_annualreturnmonthchange SET new_month = 6 WHERE id = %s", [change.pk]
    )
    assert refused("DELETE FROM registry_annualreturnmonthchange WHERE id = %s", [change.pk])


@pytest.fixture
def second_company(company, users):
    other = save_new(
        None,
        Entity(
            name="Rimu Test Farms Limited",
            company_number="9000002",
            annual_return_month=9,
            office=Entity.Office.KREA,
        ),
    )
    save_new(None, EntityRole(entity=other, role="B", start_date=datetime.date(2022, 1, 1)))
    return other


def names(response):
    body = response.content.decode()
    found = [n for n in ("Kōwhai Test Holdings Limited", "Rimu Test Farms Limited") if n in body]
    return sorted(found, key=body.index)


def test_search_filter_and_sort(login, company, second_company, users):
    client = login(Role.READ_ONLY)
    both = ["Kōwhai Test Holdings Limited", "Rimu Test Farms Limited"]
    assert names(client.get("/")) == both
    assert names(client.get("/?sort=name&dir=desc")) == both[::-1]
    assert names(client.get("/?sort=month&dir=desc")) == both[::-1]
    assert names(client.get("/?q=rimu")) == both[1:]
    assert names(client.get("/?q=9000001")) == both[:1]
    assert names(client.get("/?q=9429000000017")) == both[:1]
    assert names(client.get("/?month=9")) == both[1:]
    assert names(client.get("/?office=whakatane")) == both[:1]
    assert names(client.get("/?role=B")) == both[1:]
    assert names(client.get("/?role=A")) == both[:1]
    assert names(client.get(f"/?manager={users[Role.CLIENT_MANAGER].pk}")) == both[:1]
    assert names(client.get("/?manager=none")) == both[1:]


def test_an_ended_role_no_longer_counts(login, company, second_company):
    role = second_company.roles.get()
    role.end_date = datetime.date(2023, 1, 1)
    role.save()
    client = login(Role.READ_ONLY)
    assert names(client.get("/?role=B")) == []
    assert names(client.get("/?role=none")) == ["Rimu Test Farms Limited"]
