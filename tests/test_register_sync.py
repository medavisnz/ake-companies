"""Stage 2: the ingestion endpoint, the Passed/Mismatch view, events and unmatched snapshots."""

import datetime
import json
import logging

import pytest
from django.db import connection
from django.urls import get_resolver, reverse

from accounts.models import Role
from audit.models import AuditLog
from audit.services import save_new
from registry import register
from registry.models import (
    AnnualReturnMonthChange,
    Entity,
    Event,
    Filing,
    IgnoredRegisterCompany,
    RegisterSnapshot,
)

from .conftest import ALL_ROLES, EDITORS, SECRET_STRINGS, TEST_SECRET

URL = "/api/ingest/register-snapshot"
CAN_OPEN = set(ALL_ROLES) - {Role.READ_ONLY.value}


def payload(**changes):
    """A snapshot that agrees with the `company` fixture."""
    data = {
        "nzbn": "9429000000017",
        "company_number": "9000001",
        "legal_name": "KŌWHAI TEST HOLDINGS LIMITED",
        "entity_status": "Registered",
        "registration_date": "2020-02-14",
        "registered_address": "1 Sample Street, Testville, 0000",
        "annual_return_month": "May",
        "directors_count": 0,
        "shareholders_count": 0,
        "total_shares": 0,
        "checked_at": "2026-12-10T02:30:00.000Z",
    }
    data.update(changes)
    return {k: v for k, v in data.items() if v is not ...}


def post(client, data, secret=TEST_SECRET):
    headers = {"X-Ake-Secret": secret} if secret is not None else {}
    return client.post(URL, json.dumps(data), content_type="application/json", headers=headers)


# --- the endpoint ------------------------------------------------------------------


def test_snapshot_is_refused_without_the_secret(client, company):
    assert post(client, payload(), secret=None).status_code == 401
    assert post(client, payload(), secret="wrong").status_code == 401
    assert RegisterSnapshot.objects.count() == 0


def test_endpoint_refuses_everything_when_no_secret_is_configured(client, company, settings):
    settings.N8N_SHARED_SECRET = ""
    assert post(client, payload(), secret="").status_code == 503
    assert RegisterSnapshot.objects.count() == 0


def test_endpoint_is_post_only_and_needs_no_sign_in(client, company):
    assert client.get(URL).status_code == 405
    response = post(client, payload())
    assert response.status_code == 201
    assert response.json() == {
        "status": "stored",
        "matched_company": True,
        "fields_not_understood": [],
    }


def test_the_same_snapshot_posted_twice_is_stored_once(client, company):
    assert post(client, payload()).status_code == 201
    again = post(client, payload())
    assert (again.status_code, again.json()["status"]) == (200, "already_stored")
    assert RegisterSnapshot.objects.count() == 1


def test_raw_json_and_unknown_fields_are_kept(client, company):
    post(client, payload(a_field_added_later={"anything": [1, 2]}))
    snapshot = RegisterSnapshot.objects.get()
    assert snapshot.raw["a_field_added_later"] == {"anything": [1, 2]}
    assert snapshot.legal_name == "KŌWHAI TEST HOLDINGS LIMITED"
    assert snapshot.annual_return_month == 5


def test_missing_optional_fields_are_not_supplied_rather_than_empty(client, company):
    post(client, payload(registered_address=..., directors_count=None, total_shares=...))
    snapshot = RegisterSnapshot.objects.get()
    assert "registered_address" not in snapshot.supplied
    assert "directors_count" not in snapshot.supplied
    sections = register.compare(company, snapshot)
    assert register.find_row(sections, "registered_office").state == register.NOT_SUPPLIED
    assert register.find_row(sections, "directors_count").state == register.NOT_SUPPLIED


def test_a_value_the_app_cannot_read_is_kept_but_not_trusted(client, company):
    response = post(client, payload(annual_return_month="Mayvember", directors_count="two"))
    assert response.status_code == 201
    assert sorted(response.json()["fields_not_understood"]) == [
        "annual_return_month",
        "directors_count",
    ]
    snapshot = RegisterSnapshot.objects.get()
    assert snapshot.raw["annual_return_month"] == "Mayvember"
    assert snapshot.annual_return_month is None


@pytest.mark.parametrize(
    "bad",
    [
        payload(nzbn="123"),
        payload(nzbn=...),
        payload(checked_at="yesterday"),
        payload(checked_at=...),
        [payload()],
    ],
)
def test_a_snapshot_that_cannot_be_stored_is_rejected(client, company, bad):
    response = post(client, bad)
    assert response.status_code == 400
    assert RegisterSnapshot.objects.count() == 0


def test_invalid_json_is_rejected(client):
    response = client.post(
        URL, "{not json", content_type="application/json", headers={"X-Ake-Secret": TEST_SECRET}
    )
    assert response.status_code == 400


def test_repeated_wrong_secrets_lock_the_caller_out(client, company, settings):
    settings.API_FAILED_ATTEMPTS_PER_MINUTE = 3
    for _ in range(3):
        assert post(client, payload(), secret="wrong").status_code == 401
    # Even the right secret is refused until the lock-out passes.
    assert post(client, payload()).status_code == 429
    assert RegisterSnapshot.objects.count() == 0


def test_too_many_requests_are_slowed_down(client, company, settings):
    settings.API_RATE_LIMIT_PER_MINUTE = 2
    assert post(client, payload()).status_code == 201
    assert post(client, payload()).status_code == 200
    assert post(client, payload()).status_code == 429


def test_attempts_are_logged_without_the_body_or_the_secret(client, company, caplog):
    caplog.set_level(logging.DEBUG)
    post(client, payload(registered_address="77 Body Only Avenue"))
    post(client, payload(), secret="a-wrong-secret-value")
    text = caplog.text
    assert "/api/ingest/register-snapshot" in text
    assert "401" in text and "201" in text
    for hidden in ["77 Body Only Avenue", "KŌWHAI", TEST_SECRET, "a-wrong-secret-value"]:
        assert hidden not in text


def test_every_api_address_checks_the_shared_secret():
    """/api/ skips sign-in, so each view there must check the secret itself."""
    found = 0
    for pattern in get_resolver().url_patterns:
        for item in getattr(pattern, "url_patterns", [pattern]):
            if str(item.pattern).startswith("api/"):
                found += 1
                assert getattr(item.callback, "checks_shared_secret", False), str(item.pattern)
    assert found >= 1


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE registry_registersnapshot SET legal_name = 'x'",
        "DELETE FROM registry_registersnapshot",
    ],
)
def test_snapshots_cannot_be_changed_or_removed(client, company, sql):
    post(client, payload())
    with pytest.raises(Exception, match="not allowed"), connection.cursor() as cursor:
        cursor.execute(sql)


def test_new_tables_have_the_guard_triggers(db):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT tgname FROM pg_trigger "
            "WHERE tgrelid = 'registry_ignoredregistercompany'::regclass"
        )
        names = {row[0] for row in cursor.fetchall()}
    assert {"ake_no_delete", "ake_no_truncate"} <= names


# --- the Passed/Mismatch view ---------------------------------------------------------


def test_sections_passed_partly_and_not_yet_available(company):
    snapshot, _ = register.ingest(payload())
    sections = {s.key: s for s in register.compare(company, snapshot)}
    assert sections["details"].status == register.PASSED
    # Only part of these can be checked with today's data: never shown as Passed.
    assert sections["addresses"].status == register.PARTLY
    assert sections["directors"].status == register.PARTLY
    assert sections["shareholdings"].status == register.PARTLY
    assert register.overall(sections.values()) == register.PASSED


def test_a_section_with_nothing_comparable_is_not_yet_available(company):
    snapshot, _ = register.ingest(payload(directors_count=...))
    sections = {s.key: s for s in register.compare(company, snapshot)}
    assert sections["directors"].status == register.UNAVAILABLE
    assert sections["directors"].status_label == "Not yet available"


def test_name_and_address_ignore_case_and_punctuation_but_real_differences_show(company):
    snapshot, _ = register.ingest(payload(registered_address="2 Other Road, Testville"))
    sections = register.compare(company, snapshot)
    assert register.find_row(sections, "name").state == register.MATCH
    row = register.find_row(sections, "registered_office")
    assert row.state == register.MISMATCH
    assert (row.ours, row.register) == (
        "1 Sample Street, Testville 0000",
        "2 Other Road, Testville",
    )
    assert register.has_unresolved_mismatch(company)


def test_last_return_compares_only_when_ake_holds_a_lodged_return(company):
    snapshot, _ = register.ingest(payload(annual_return_last_filed="2026-05-20"))
    row = register.find_row(register.compare(company, snapshot), "last_return")
    assert row.state == register.NOT_RECORDED
    save_new(
        None,
        Filing(entity=company, filing_type="annual_return", period_year=2025, status="lodged"),
    )
    row = register.find_row(register.compare(company, snapshot), "last_return")
    assert row.state == register.MISMATCH


@pytest.mark.parametrize("role", ALL_ROLES)
def test_who_can_see_the_register_check(login, company, role):
    register.ingest(payload(legal_name="SOMETHING ELSE TEST LIMITED"))
    response = login(role).get(reverse("register-check", args=[company.pk]))
    if role in CAN_OPEN:
        assert response.status_code == 200
        body = response.content.decode()
        assert "SOMETHING ELSE TEST LIMITED" in body and "Mismatch" in body
        assert ("Accept the register" in body) == (role in EDITORS)
        assert ("Our record is right" in body) == (role in EDITORS)
    else:
        assert response.status_code == 403


def test_a_client_manager_cannot_see_another_managers_register_check(client, users, company):
    register.ingest(payload())
    client.force_login(users["other_manager"])
    assert client.get(reverse("register-check", args=[company.pk])).status_code == 403


def test_register_pages_show_no_restricted_information(login, company, person):
    register.ingest(payload(directors_count=5))
    for name, args in [("register-check", [company.pk]), ("register-overview", [])]:
        body = login(Role.APPROVER).get(reverse(name, args=args)).content.decode()
        for secret in SECRET_STRINGS:
            assert secret not in body


# --- accept the register's value -------------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_editors_can_accept_the_registers_value(login, company, role):
    register.ingest(payload(legal_name="KŌWHAI TEST RENAMED LIMITED"))
    url = reverse("register-accept", args=[company.pk, "name"])
    response = login(role).post(url, {"reason": "Confirmed with the client."})
    company.refresh_from_db()
    if role in EDITORS:
        assert response.status_code == 302
        assert company.name == "KŌWHAI TEST RENAMED LIMITED"
    else:
        assert response.status_code == 403
        assert company.name == "Kōwhai Test Holdings Limited"


def test_accepting_changes_one_field_needs_a_reason_and_is_audited(login, users, company):
    register.ingest(payload(legal_name="KŌWHAI TEST RENAMED LIMITED", company_number="9000002"))
    client = login(Role.COMPANY_SECRETARIAL)
    url = reverse("register-accept", args=[company.pk, "name"])
    assert client.post(url, {"reason": ""}).status_code == 200
    company.refresh_from_db()
    assert company.name == "Kōwhai Test Holdings Limited"

    client.post(url, {"reason": "Name change certificate sighted."})
    company.refresh_from_db()
    assert company.name == "KŌWHAI TEST RENAMED LIMITED"
    assert company.company_number == "9000001"  # the other mismatch is untouched
    entry = AuditLog.objects.filter(action="register_accepted").get()
    assert entry.actor == users[Role.COMPANY_SECRETARIAL]
    assert entry.reason == "Name change certificate sighted."
    assert entry.before == {"Name": "Kōwhai Test Holdings Limited"}
    assert entry.after["Name"] == "KŌWHAI TEST RENAMED LIMITED"
    assert "Register check of 10/12/2026" in entry.after["Source"]


def test_accepting_the_return_month_keeps_the_month_history(login, company):
    register.ingest(payload(annual_return_month="August"))
    url = reverse("register-accept", args=[company.pk, "annual_return_month"])
    login(Role.ADMINISTRATOR).post(url, {"reason": "Register is right."})
    company.refresh_from_db()
    assert company.annual_return_month == 8
    change = AnnualReturnMonthChange.objects.filter(entity=company).latest("id")
    assert (change.previous_month, change.new_month) == (5, 8)


@pytest.mark.parametrize(
    "field", ["registered_office", "directors_count", "shareholders_count", "total_shares"]
)
def test_accept_is_never_offered_for_the_share_ledger_addresses_or_counts(login, company, field):
    register.ingest(
        payload(
            registered_address="9 Else", directors_count=7, shareholders_count=7, total_shares=7
        )
    )
    client = login(Role.ADMINISTRATOR)
    response = client.post(reverse("register-accept", args=[company.pk, field]), {"reason": "x"})
    assert response.status_code == 404
    assert not AuditLog.objects.filter(action="register_accepted").exists()


def test_accept_is_refused_when_there_is_no_mismatch(login, company):
    register.ingest(payload())
    url = reverse("register-accept", args=[company.pk, "name"])
    assert login(Role.ADMINISTRATOR).post(url, {"reason": "x"}).status_code == 404


# --- our record is right, and events ----------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_editors_can_say_our_record_is_right(login, company, role):
    register.ingest(payload(directors_count=3))
    url = reverse("register-dispute", args=[company.pk, "directors_count"])
    response = login(role).post(url, {"note": "Resignation filed, register not yet updated."})
    opened = Event.objects.filter(event_type=Event.REGISTER_CORRECTION)
    if role in EDITORS:
        assert response.status_code == 302
        event = opened.get()
        assert event.is_open and event.field_key == "directors_count"
        assert "register shows 3" in event.description
        assert AuditLog.objects.filter(object_type="event", action="create").exists()
    else:
        assert response.status_code == 403
        assert not opened.exists()


def test_a_correction_event_closes_itself_when_the_register_agrees(login, company):
    register.ingest(payload(directors_count=3))
    url = reverse("register-dispute", args=[company.pk, "directors_count"])
    login(Role.COMPANY_SECRETARIAL).post(url, {"note": ""})
    assert register.has_unresolved_mismatch(company)  # still a mismatch until the register changes
    register.ingest(payload(directors_count=0, checked_at="2026-12-17T02:30:00Z"))
    event = Event.objects.get(event_type=Event.REGISTER_CORRECTION)
    assert not event.is_open
    assert "now agrees" in event.close_reason
    assert not register.has_unresolved_mismatch(company)


def test_an_unexplained_change_between_two_snapshots_opens_an_event(company):
    register.ingest(payload())
    assert not Event.objects.exists()
    register.ingest(payload(entity_status="Removed", checked_at="2026-12-17T02:30:00Z"))
    event = Event.objects.get()
    assert event.event_type == Event.REGISTER_CHANGE
    assert event.is_open and event.field_key == "status"
    assert "changed from Registered to Removed" in event.description
    assert AuditLog.objects.filter(object_type="event", actor__isnull=True).exists()


def test_a_change_that_akes_record_explains_opens_no_event(company):
    register.ingest(payload())
    company.name = "Kōwhai Test Renamed Limited"
    company.save()
    register.ingest(
        payload(legal_name="KŌWHAI TEST RENAMED LIMITED", checked_at="2026-12-17T02:30:00Z")
    )
    assert not Event.objects.exists()


def test_an_older_snapshot_arriving_late_opens_no_event(company):
    register.ingest(payload())
    register.ingest(payload(entity_status="Removed", checked_at="2026-11-01T02:30:00Z"))
    assert not Event.objects.exists()
    assert register.latest_snapshot(company).entity_status == "Registered"


def test_closing_an_event_needs_a_date_and_reason_and_keeps_it(login, company):
    register.ingest(payload())
    register.ingest(payload(total_shares=500, checked_at="2026-12-17T02:30:00Z"))
    event = Event.objects.get()
    url = reverse("event-close", args=[company.pk, event.pk])
    assert login(Role.APPROVER).post(url, {"date": "2026-12-18", "reason": "x"}).status_code == 403
    client = login(Role.COMPANY_SECRETARIAL)
    assert client.post(url, {"date": "2026-12-18", "reason": ""}).status_code == 200
    client.post(url, {"date": "2026-12-18", "reason": "Share issue recorded in the ledger."})
    event.refresh_from_db()
    assert (event.status, event.closed_on) == ("closed", datetime.date(2026, 12, 18))


# --- unmatched snapshots ------------------------------------------------------------------

UNKNOWN = {
    "nzbn": "9429000099900",
    "legal_name": "RĀTĀ TEST UNKNOWN LIMITED",
    "company_number": "9900001",
}


def test_an_unmatched_snapshot_is_stored_for_review(client, company):
    response = post(client, payload(**UNKNOWN))
    assert response.status_code == 201
    assert response.json()["matched_company"] is False
    assert [u["snapshot"].nzbn for u in register.unmatched_snapshots()] == ["9429000099900"]


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_editors_see_and_act_on_the_unmatched_list(login, company, role):
    register.ingest(payload(**UNKNOWN))
    client = login(role)
    overview = client.get(reverse("register-overview"))
    if role == Role.READ_ONLY:
        assert overview.status_code == 403
    else:
        assert ("RĀTĀ TEST UNKNOWN LIMITED" in overview.content.decode()) == (role in EDITORS)
    for name in ["unmatched-link", "unmatched-create", "unmatched-ignore"]:
        response = client.get(reverse(name, args=["9429000099900"]))
        assert response.status_code == (200 if role in EDITORS else 403)


def test_link_an_unmatched_snapshot_to_an_existing_company(login, users, company):
    other = save_new(None, Entity(name="Rātā Test Unknown Limited", office="krea"))
    register.ingest(payload(**UNKNOWN))
    url = reverse("unmatched-link", args=["9429000099900"])
    client = login(Role.COMPANY_SECRETARIAL)
    assert client.post(url, {"company": other.pk, "reason": ""}).status_code == 200
    # A company that already has an NZBN can't be chosen.
    assert client.post(url, {"company": company.pk, "reason": "x"}).status_code == 200
    client.post(url, {"company": other.pk, "reason": "Same company, NZBN was missing."})
    other.refresh_from_db()
    assert other.nzbn == "9429000099900"
    assert register.unmatched_snapshots() == []
    assert register.latest_snapshot(other) is not None
    entry = AuditLog.objects.filter(entity=other, action="update").get()
    assert entry.after == {"NZBN": "9429000099900"}
    assert "Same company" in entry.reason


def test_create_a_company_from_an_unmatched_snapshot(login, company):
    register.ingest(payload(**UNKNOWN))
    url = reverse("unmatched-create", args=["9429000099900"])
    client = login(Role.ADMINISTRATOR)
    assert "RĀTĀ TEST UNKNOWN LIMITED" in client.get(url).content.decode()
    data = {
        "name": "Rātā Test Unknown Limited",
        "entity_type": "company",
        "company_number": "9900001",
        "nzbn": "9429000099900",
        "status": "registered",
        "incorporation_date": "2020-02-14",
        "annual_return_month": "5",
        "office": "whakatane",
    }
    assert client.post(url, {**data, "nzbn": "9429000099955"}).status_code == 200
    assert client.post(url, data).status_code == 302
    created = Entity.objects.get(nzbn="9429000099900")
    entry = AuditLog.objects.get(entity=created, action="create")
    assert "Created from the register snapshot" in entry.reason
    assert register.unmatched_snapshots() == []


def test_ignore_needs_a_reason_and_can_be_undone(login, company):
    register.ingest(payload(**UNKNOWN))
    client = login(Role.COMPANY_SECRETARIAL)
    url = reverse("unmatched-ignore", args=["9429000099900"])
    assert client.post(url, {"reason": ""}).status_code == 200
    assert not IgnoredRegisterCompany.objects.exists()
    client.post(url, {"reason": "Not a client. Sent in error."})
    ignored = IgnoredRegisterCompany.objects.get()
    assert register.unmatched_snapshots() == []
    assert AuditLog.objects.filter(object_type="ignoredregistercompany", action="create").exists()
    # A later snapshot for it is still stored, and still not listed.
    register.ingest(payload(**UNKNOWN, checked_at="2026-12-17T02:30:00Z"))
    assert RegisterSnapshot.objects.count() == 2
    assert register.unmatched_snapshots() == []
    client.post(
        reverse("ignored-end", args=[ignored.pk]),
        {"date": "2026-12-18", "reason": "Became a client."},
    )
    assert len(register.unmatched_snapshots()) == 1


def test_company_page_shows_the_register_summary(login, company):
    client = login(Role.CLIENT_MANAGER)
    assert (
        "No register snapshot has been received"
        in client.get(reverse("company-detail", args=[company.pk])).content.decode()
    )
    register.ingest(payload(company_number="9000099"))
    body = client.get(reverse("company-detail", args=[company.pk])).content.decode()
    assert "Company details: Mismatch" in body


def test_seed_and_fixture_load(db, capsys):
    from django.core.management import call_command

    call_command("seed_demo")
    call_command("seed_demo")  # safe to run twice
    assert len(register.unmatched_snapshots()) == 2
    assert Event.objects.filter(event_type=Event.REGISTER_CHANGE).count() == 2
    call_command("load_register_snapshots", "fixtures/register-snapshot-example.json")
    first = Entity.objects.get(company_number="9000001")
    assert register.has_unresolved_mismatch(first)
