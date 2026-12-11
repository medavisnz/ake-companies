"""Stage 3: the annual return cycle - due list, client confirmation, named approval, lodgement."""

import datetime
import json
from decimal import Decimal

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, RoleAssignment
from audit.models import AuditLog
from audit.services import save_changes, save_new
from registry import filings, register
from registry.models import (
    Address,
    AnnualReturnReminder,
    AppSetting,
    Entity,
    Filing,
    Officer,
    Person,
)

from .conftest import ALL_ROLES, EDITORS, SECRET_STRINGS, TEST_SECRET
from .test_register_sync import payload

LINK = "https://example.invalid/fyi/made-up-document"
YEAR = 2026
RESULT_URL = "/api/filing-result"


@pytest.fixture
def draft(users, company):
    return filings.start_return(users[Role.COMPANY_SECRETARIAL], company, YEAR)


@pytest.fixture
def confirmed(users, draft):
    filings.record_client_confirmation(
        users[Role.CLIENT_MANAGER], draft, datetime.date(2026, 5, 2), "email", LINK
    )
    return draft


@pytest.fixture
def approved(users, confirmed):
    return filings.approve(users[Role.APPROVER], confirmed)


LODGE = {
    "lodged_on": "2026-05-10",
    "reference": "TEST-REF-1",
    "fee": "12.34",
    "evidence_link": LINK,
}


def post_result(client, data, secret=TEST_SECRET):
    headers = {"X-Ake-Secret": secret} if secret else {}
    body = json.dumps(data)
    return client.post(RESULT_URL, body, content_type="application/json", headers=headers)


# --- starting and the client confirmation ---------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_editors_start_a_return(login, company, role):
    response = login(role).post(reverse("return-start", args=[company.pk]), {"year": YEAR})
    assert response.status_code == (302 if role in EDITORS else 403)
    assert Filing.objects.filter(entity=company).exists() == (role in EDITORS)


def test_starting_records_who_prepared_it_and_only_one_per_year(login, users, company):
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(reverse("return-start", args=[company.pk]), {"year": YEAR})
    client.post(reverse("return-start", args=[company.pk]), {"year": YEAR})
    filing = Filing.objects.get(entity=company)
    assert filing.prepared_by == users[Role.COMPANY_SECRETARIAL]
    assert AuditLog.objects.filter(object_type="filing", action="create").count() == 1


def test_no_return_can_be_started_for_the_year_of_incorporation(login, company):
    response = login(Role.ADMINISTRATOR).post(
        reverse("return-start", args=[company.pk]), {"year": 2020}
    )
    assert response.status_code == 302
    assert not Filing.objects.exists()


def test_pack_status_is_tracked_and_sending_moves_to_awaiting_client(login, draft):
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(reverse("filing-pack", args=[draft.pk]), {"pack_status": "sent"})
    draft.refresh_from_db()
    assert (draft.pack_status, draft.status) == ("sent", "awaiting_client")
    assert (
        login(Role.APPROVER)
        .post(reverse("filing-pack", args=[draft.pk]), {"pack_status": "returned"})
        .status_code
        == 403
    )


@pytest.mark.parametrize("role", [*ALL_ROLES, "other_manager"])
def test_who_can_record_client_confirmation(client, users, draft, role):
    client.force_login(users[role])
    response = client.post(
        reverse("filing-confirm", args=[draft.pk]),
        {"confirmed_on": "2026-05-02", "method": "phone", "link": LINK},
    )
    draft.refresh_from_db()
    allowed = role in EDITORS or role == Role.CLIENT_MANAGER  # the company's own manager
    assert response.status_code == (302 if allowed else 403)
    assert (draft.status == "confirmed") == allowed


def test_client_confirmation_records_date_method_who_and_link(login, users, draft):
    client = login(Role.CLIENT_MANAGER)
    url = reverse("filing-confirm", args=[draft.pk])
    for missing in ["confirmed_on", "method", "link"]:
        data = {"confirmed_on": "2026-05-02", "method": "e_sign", "link": LINK}
        del data[missing]
        assert client.post(url, data).status_code == 200  # refused: shown the form again
    tomorrow = (timezone.localdate() + datetime.timedelta(days=1)).isoformat()
    future = {"confirmed_on": tomorrow, "method": "e_sign", "link": LINK}
    assert client.post(url, future).status_code == 200
    client.post(url, {"confirmed_on": "2026-05-02", "method": "e_sign", "link": LINK})
    draft.refresh_from_db()
    assert draft.client_confirmed_on == datetime.date(2026, 5, 2)
    assert draft.client_confirmation_method == "e_sign"
    assert draft.client_confirmation_link == LINK
    assert draft.client_confirmation_recorded_by == users[Role.CLIENT_MANAGER]
    entry = AuditLog.objects.get(action="client_confirmed")
    assert entry.actor == users[Role.CLIENT_MANAGER]


# --- named approval ----------------------------------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_the_approver_role_can_approve(login, users, confirmed, role):
    response = login(role).post(reverse("filing-approve", args=[confirmed.pk]))
    confirmed.refresh_from_db()
    if role == Role.APPROVER:
        assert response.status_code == 302
        assert confirmed.status == "approved"
        assert confirmed.approver == users[Role.APPROVER]
        assert confirmed.approved_at is not None
        entry = AuditLog.objects.get(action="approved")
        assert entry.actor == users[Role.APPROVER]
        assert entry.after["Approver"] == str(users[Role.APPROVER])
    else:
        assert response.status_code == 403  # an Administrator without the Approver role too
        assert confirmed.status == "confirmed"


def test_the_approver_cannot_be_the_person_who_prepared_the_filing(client, users, company):
    both = users[Role.COMPANY_SECRETARIAL]
    RoleAssignment.objects.create(user=both, role=Role.APPROVER)
    both = type(both).objects.get(pk=both.pk)  # a fresh copy, so the new role is seen
    filing = filings.start_return(both, company, YEAR)
    filings.record_client_confirmation(both, filing, datetime.date(2026, 5, 2), "email", LINK)
    client.force_login(both)
    client.post(reverse("filing-approve", args=[filing.pk]))
    filing.refresh_from_db()
    assert filing.status == "confirmed" and filing.approver is None
    with pytest.raises(filings.FilingRuleError, match="someone else must approve"):
        filings.approve(both, filing)


def test_no_approval_before_the_client_has_confirmed(login, draft):
    login(Role.APPROVER).post(reverse("filing-approve", args=[draft.pk]))
    draft.refresh_from_db()
    assert draft.status == "draft"


def test_no_approval_while_the_company_has_an_unresolved_mismatch(login, users, confirmed, company):
    register.ingest(payload(company_number="9000099"))
    client = login(Role.APPROVER)
    client.post(reverse("filing-approve", args=[confirmed.pk]))
    confirmed.refresh_from_db()
    assert confirmed.status == "confirmed"
    body = client.get(reverse("filing-detail", args=[confirmed.pk])).content.decode()
    assert "unresolved mismatch" in body and "Approve this filing" not in body
    # "Our record is right" alone doesn't resolve it: the register still disagrees.
    snapshot, sections, _ = register.check(company)
    register.open_correction(None, company, register.find_row(sections, "company_number"), snapshot)
    assert filings.approval_blockers(confirmed, users[Role.APPROVER])
    # Once resolved, it can be approved.
    company.company_number = "9000099"
    save_changes(None, company)
    client.post(reverse("filing-approve", args=[confirmed.pk]))
    confirmed.refresh_from_db()
    assert confirmed.status == "approved"


def change_name(company):
    company.name = "Kōwhai Test Renamed Limited"
    save_changes(None, company, reason="Made-up change.")


def end_address(company):
    address = company.addresses.get()
    address.effective_to = timezone.localdate() - datetime.timedelta(days=1)
    save_changes(None, address, action="end")


def add_director(company):
    someone = save_new(None, Person(full_name="Tester Madeup New Director"))
    save_new(None, Officer(entity=company, person=someone, appointed_on=datetime.date(2026, 1, 1)))


def change_director_home_address(company):
    officer = company.officers.get()
    officer.person.residential_address = "7 Another Made-up Way"
    save_changes(None, officer.person)


@pytest.mark.parametrize(
    "change", [change_name, end_address, add_director, change_director_home_address]
)
def test_approval_lapses_if_the_companys_details_change(users, approved, company, person, change):
    # `person` is a director of the company; approve again now that they are on record.
    filings._lapse(approved, "test set-up")
    approved = filings.approve(users[Role.APPROVER], approved)
    assert approved.status == "approved"
    change(company)
    approved.refresh_from_db()
    assert approved.status == "confirmed"
    assert approved.approver is None and approved.approved_at is None
    entry = AuditLog.objects.filter(action="approval_lapsed").latest("id")
    assert "details changed" in entry.reason
    assert entry.before["Approver"]  # the log still shows who had approved
    assert "fingerprint" not in json.dumps([entry.before, entry.after]).lower()
    for secret in [*SECRET_STRINGS, "7 Another Made-up Way"]:
        assert secret not in json.dumps([entry.before, entry.after, entry.reason])


def test_a_change_that_is_not_a_company_detail_does_not_lapse_the_approval(approved, company):
    company.notes = "A made-up note."
    save_changes(None, company)
    approved.refresh_from_db()
    assert approved.status == "approved"


def test_a_lapsed_approval_can_be_given_again(users, approved, company):
    change_name(company)
    approved.refresh_from_db()
    again = filings.approve(users[Role.APPROVER], approved)
    assert again.status == "approved"


# --- manual lodgement ----------------------------------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_editors_record_a_manual_lodgement(login, users, approved, role):
    data = {**LODGE, "lodged_by": users[Role.COMPANY_SECRETARIAL].pk}
    response = login(role).post(reverse("filing-lodge-manual", args=[approved.pk]), data)
    approved.refresh_from_db()
    assert response.status_code == (302 if role in EDITORS else 403)
    assert (approved.status == "lodged") == (role in EDITORS)


def test_manual_lodgement_records_date_reference_who_fee_and_evidence(login, users, approved):
    client = login(Role.COMPANY_SECRETARIAL)
    url = reverse("filing-lodge-manual", args=[approved.pk])
    full = {**LODGE, "lodged_by": users[Role.ADMINISTRATOR].pk}
    for missing in full:
        data = {k: v for k, v in full.items() if k != missing}
        assert client.post(url, data).status_code == 200, missing
    approved.refresh_from_db()
    assert approved.status == "approved"

    client.post(url, full)
    approved.refresh_from_db()
    assert approved.status == "lodged"
    assert approved.lodgement_method == "manual"
    assert approved.lodged_on == datetime.date(2026, 5, 10)
    assert approved.mbie_reference == "TEST-REF-1"
    assert approved.lodged_by == users[Role.ADMINISTRATOR]
    assert approved.lodgement_recorded_by == users[Role.COMPANY_SECRETARIAL]
    assert approved.fee == Decimal("12.34")
    assert approved.evidence_link == LINK
    entry = AuditLog.objects.get(action="lodged")
    assert entry.actor == users[Role.COMPANY_SECRETARIAL]
    assert entry.after["MBIE reference"] == "TEST-REF-1"


def test_a_manual_lodgement_needs_the_named_approval_first(login, users, confirmed):
    data = {**LODGE, "lodged_by": users[Role.COMPANY_SECRETARIAL].pk}
    login(Role.COMPANY_SECRETARIAL).post(reverse("filing-lodge-manual", args=[confirmed.pk]), data)
    confirmed.refresh_from_db()
    assert confirmed.status == "confirmed"


def test_a_lodged_filing_cannot_be_changed(login, users, approved):
    data = {**LODGE, "lodged_by": users[Role.COMPANY_SECRETARIAL].pk}
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(reverse("filing-lodge-manual", args=[approved.pk]), data)
    for name, body in [
        ("filing-pack", {"pack_status": "prepared"}),
        ("filing-cancel", {"reason": "x"}),
        ("filing-lodged-outside", {"lodged_on": "2026-05-11", "lodged_by_other": "x"}),
        ("filing-lodge-manual", {**data, "reference": "CHANGED"}),
    ]:
        client.post(reverse(name, args=[approved.pk]), body)
    approved.refresh_from_db()
    assert (approved.status, approved.mbie_reference) == ("lodged", "TEST-REF-1")
    with pytest.raises(Exception, match="cannot be changed once it is lodged"):
        with connection.cursor() as cursor:
            cursor.execute("UPDATE registry_filing SET fee = 1 WHERE id = %s", [approved.pk])


def test_filed_outside_ake_needs_no_approval_but_says_who(login, users, draft):
    client = login(Role.COMPANY_SECRETARIAL)
    url = reverse("filing-lodged-outside", args=[draft.pk])
    assert client.post(url, {"lodged_on": "2026-05-09"}).status_code == 200
    client.post(
        url,
        {"lodged_on": "2026-05-09", "lodged_by_other": "The client", "note": "On the register."},
    )
    draft.refresh_from_db()
    assert (draft.status, draft.lodgement_method) == ("lodged", "outside_ake")
    assert draft.lodged_by_other == "The client" and draft.approver is None
    assert draft.lodgement_recorded_by == users[Role.COMPANY_SECRETARIAL]


def test_a_lodged_return_moves_the_next_return_due_on(login, users, approved, company):
    client = login(Role.COMPANY_SECRETARIAL)
    data = {**LODGE, "lodged_by": users[Role.COMPANY_SECRETARIAL].pk}
    client.post(reverse("filing-lodge-manual", args=[approved.pk]), data)
    body = client.get(reverse("company-detail", args=[company.pk])).content.decode()
    assert "31/05/2027 (2027 return)" in body


def test_cancel_needs_a_reason_and_lets_a_new_one_start(login, draft, company):
    client = login(Role.COMPANY_SECRETARIAL)
    url = reverse("filing-cancel", args=[draft.pk])
    assert client.post(url, {"reason": ""}).status_code == 200
    client.post(url, {"reason": "Started for the wrong year."})
    draft.refresh_from_db()
    assert draft.status == "cancelled" and draft.cancel_reason
    client.post(reverse("return-start", args=[company.pk]), {"year": YEAR})
    assert Filing.objects.filter(entity=company).count() == 2


# --- the filing request stub and the result endpoint ---------------------------------------------


def test_request_filing_refuses_because_the_connection_is_not_set_up(login, approved):
    client = login(Role.COMPANY_SECRETARIAL)
    response = client.post(reverse("filing-request", args=[approved.pk]), follow=True)
    assert "filing connection isn&#x27;t set up" in response.content.decode()
    approved.refresh_from_db()
    assert approved.status == "approved"
    assert not AuditLog.objects.filter(action="filing_requested").exists()


def test_simulation_never_works_in_production(users, approved, settings):
    settings.FILING_SIMULATION_ENABLED = True
    settings.IS_PRODUCTION = True
    with pytest.raises(filings.FilingRuleError, match="isn't set up"):
        filings.request_filing(users[Role.COMPANY_SECRETARIAL], approved)


def test_request_filing_needs_a_current_approval_even_in_simulation(users, confirmed, settings):
    settings.FILING_SIMULATION_ENABLED = True
    with pytest.raises(filings.FilingRuleError, match="named approval"):
        filings.request_filing(users[Role.COMPANY_SECRETARIAL], confirmed)


@pytest.mark.parametrize("outcome", ["lodged", "failed"])
def test_in_development_a_request_can_be_given_a_simulated_result(
    login, approved, settings, outcome
):
    settings.FILING_SIMULATION_ENABLED = True
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(reverse("filing-request", args=[approved.pk]))
    approved.refresh_from_db()
    assert approved.status == "filing_requested"
    client.post(reverse("filing-simulate", args=[approved.pk]), {"outcome": outcome})
    approved.refresh_from_db()
    if outcome == "lodged":
        assert (approved.status, approved.lodgement_method) == ("lodged", "simulated")
        assert approved.mbie_reference.startswith("SIMULATED-")
    else:
        assert approved.status == "failed" and approved.filing_error
        assert approved.approver is not None  # can still be lodged manually


def test_simulate_is_not_there_when_simulation_is_off(login, approved):
    client = login(Role.COMPANY_SECRETARIAL)
    response = client.post(reverse("filing-simulate", args=[approved.pk]), {"outcome": "lodged"})
    assert response.status_code == 404


def test_result_endpoint_is_protected_like_the_ingestion_endpoint(client, approved, settings):
    body = {"filing_id": approved.pk, "outcome": "lodged", "mbie_reference": "X"}
    assert post_result(client, body, secret=None).status_code == 401
    assert post_result(client, body, secret="wrong").status_code == 401
    assert client.get(RESULT_URL).status_code == 405
    settings.N8N_SHARED_SECRET = ""
    assert post_result(client, body, secret=None).status_code == 503
    approved.refresh_from_db()
    assert approved.status == "approved"


def test_a_result_is_refused_for_a_filing_that_was_never_requested(client, approved):
    body = {"filing_id": approved.pk, "outcome": "lodged", "mbie_reference": "X"}
    assert post_result(client, body).status_code == 409
    assert post_result(client, {"filing_id": 999999, "outcome": "lodged"}).status_code == 404
    assert post_result(client, {"outcome": "lodged"}).status_code == 400
    approved.refresh_from_db()
    assert approved.status == "approved"


def test_a_result_for_a_requested_filing_is_recorded_once(client, users, approved, settings):
    settings.FILING_SIMULATION_ENABLED = True
    filings.request_filing(users[Role.COMPANY_SECRETARIAL], approved)
    body = {
        "filing_id": approved.pk,
        "outcome": "lodged",
        "mbie_reference": "TEST-MBIE-77",
        "fee": "12.34",
        "lodged_at": "2026-05-10T01:00:00Z",
    }
    assert post_result(client, {**body, "mbie_reference": ""}).status_code == 409
    response = post_result(client, body)
    assert (response.status_code, response.json()["status"]) == (200, "recorded")
    approved.refresh_from_db()
    assert (approved.status, approved.lodgement_method) == ("lodged", "connection")
    assert approved.mbie_reference == "TEST-MBIE-77" and approved.fee == Decimal("12.34")
    assert approved.lodged_on == datetime.date(2026, 5, 10)
    assert AuditLog.objects.get(action="lodged").actor is None  # recorded as System
    assert post_result(client, body).json()["status"] == "already_recorded"


def test_a_failed_result_keeps_the_error_and_the_approval(client, users, approved, settings):
    settings.FILING_SIMULATION_ENABLED = True
    filings.request_filing(users[Role.COMPANY_SECRETARIAL], approved)
    body = {"filing_id": approved.pk, "outcome": "failed", "error": "Made-up register error."}
    assert post_result(client, body).status_code == 200
    approved.refresh_from_db()
    assert approved.status == "failed"
    assert approved.filing_error == "Made-up register error."
    assert AuditLog.objects.filter(action="filing_failed").exists()


# --- the fee setting ------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_only_an_administrator_changes_the_fee(login, role):
    response = login(role).post(
        reverse("app-settings"), {"annual_return_fee": "45.67", "reason": "Made-up fee."}
    )
    if role == Role.ADMINISTRATOR:
        assert response.status_code == 302
        assert filings.annual_return_fee() == Decimal("45.67")
    else:
        assert response.status_code == 403
        assert filings.annual_return_fee() is None


def test_changing_the_fee_needs_a_reason_is_audited_and_fills_the_form(login, users, approved):
    admin = login(Role.ADMINISTRATOR)
    assert admin.post(reverse("app-settings"), {"annual_return_fee": "45.67"}).status_code == 200
    admin.post(reverse("app-settings"), {"annual_return_fee": "45.67", "reason": "Made-up."})
    admin.post(reverse("app-settings"), {"annual_return_fee": "50.00", "reason": "Made-up rise."})
    entry = AuditLog.objects.filter(object_type="appsetting", action="update").get()
    assert (entry.before, entry.after) == ({"Value": "45.67"}, {"Value": "50.00"})
    assert entry.actor == users[Role.ADMINISTRATOR]
    body = admin.get(reverse("filing-lodge-manual", args=[approved.pk])).content.decode()
    assert 'value="50.00"' in body


def test_no_fee_is_built_into_the_code(db):
    assert not AppSetting.objects.exists()
    assert filings.annual_return_fee() is None


# --- the monthly due list ------------------------------------------------------------------


@pytest.mark.parametrize("role", ALL_ROLES)
def test_every_role_sees_the_due_list_but_opens_only_what_it_may(login, company, role):
    response = login(role).get(reverse("due-list"), {"year": YEAR, "month": 5})
    body = response.content.decode()
    assert response.status_code == 200 and "Kōwhai Test Holdings Limited" in body
    can_open = role != Role.READ_ONLY
    assert (reverse("company-detail", args=[company.pk]) in body) == can_open
    assert ("Start return" in body) == (role in EDITORS)


def test_due_list_shows_only_that_months_companies(login, company):
    client = login(Role.READ_ONLY)
    june = client.get(reverse("due-list"), {"year": YEAR, "month": 6})
    assert "No annual returns are due in June 2026" in june.content.decode()
    # No return in the year of incorporation.
    assert (
        "No annual returns are due"
        in client.get(reverse("due-list"), {"year": 2020, "month": 5}).content.decode()
    )


def test_anything_unfiled_by_the_20th_is_flagged_until_lodged(login, users, approved, company):
    client = login(Role.COMPANY_SECRETARIAL)
    flag = 'badge bad">Not filed by the 20th'
    today = timezone.localdate()
    company.annual_return_month = today.month
    company.save()
    Filing.objects.filter(pk=approved.pk).update(period_year=today.year)
    body = client.get(reverse("due-list")).content.decode()
    assert (flag in body) == (today.day >= 20)
    past = client.get(reverse("due-list"), {"year": YEAR - 1, "month": 5})
    assert past.status_code == 200
    company.annual_return_month = 5
    company.save()
    Filing.objects.filter(pk=approved.pk).update(period_year=YEAR)
    assert flag in client.get(reverse("due-list"), {"year": YEAR, "month": 5}).content.decode()
    data = {**LODGE, "lodged_by": users[Role.COMPANY_SECRETARIAL].pk}
    client.post(reverse("filing-lodge-manual", args=[approved.pk]), data)
    body = client.get(reverse("due-list"), {"year": YEAR, "month": 5}).content.decode()
    assert flag not in body and "Lodged 10/05/2026" in body


def test_reminder_received_tick(login, users, company):
    url = reverse("reminder-toggle", args=[company.pk])
    assert login(Role.APPROVER).post(url, {"year": YEAR, "received": "1"}).status_code == 403
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(url, {"year": YEAR, "received": "1"})
    reminder = AnnualReturnReminder.objects.get(entity=company, period_year=YEAR)
    assert reminder.received
    body = client.get(reverse("due-list"), {"year": YEAR, "month": 5}).content.decode()
    assert "☑ Received" in body
    client.post(url, {"year": YEAR, "received": "0", "back": "https://evil.example.invalid/"})
    reminder.refresh_from_db()
    assert not reminder.received
    assert AuditLog.objects.filter(object_type="annualreturnreminder").count() == 2


def test_earlier_unlodged_returns_are_listed_with_the_due_list(login, company):
    response = login(Role.READ_ONLY).get(reverse("due-list"), {"year": 2026, "month": 12})
    body = response.content.decode()
    if timezone.localdate() > datetime.date(2026, 5, 31):
        assert "Still not lodged from earlier months" in body and "Kōwhai" in body


def test_register_filed_hint_when_ake_has_no_lodged_record(login, company):
    register.ingest(payload(annual_return_last_filed="2026-05-20"))
    body = (
        login(Role.COMPANY_SECRETARIAL)
        .get(reverse("due-list"), {"year": YEAR, "month": 5})
        .content.decode()
    )
    assert "The register shows a return filed 20/05/2026" in body


# --- who sees a filing ---------------------------------------------------------------------


@pytest.mark.parametrize("role", [*ALL_ROLES, "other_manager"])
def test_filing_page_follows_the_company_page_rules(client, users, approved, person, role):
    client.force_login(users[role])
    response = client.get(reverse("filing-detail", args=[approved.pk]))
    allowed = role not in (Role.READ_ONLY, "other_manager")
    assert response.status_code == (200 if allowed else 403)
    for secret in SECRET_STRINGS:
        assert secret not in response.content.decode()


def test_new_tables_have_the_guard_triggers(db):
    for table in ["registry_annualreturnreminder", "registry_appsetting"]:
        with connection.cursor() as cursor:
            cursor.execute("SELECT tgname FROM pg_trigger WHERE tgrelid = %s::regclass", [table])
            names = {row[0] for row in cursor.fetchall()}
        assert {"ake_no_delete", "ake_no_truncate"} <= names


def test_seed_shows_each_step(db):
    from django.core.management import call_command

    call_command("seed_demo")
    call_command("seed_demo")
    statuses = set(Filing.objects.exclude(status="lodged").values_list("status", flat=True))
    assert statuses == {"awaiting_client", "confirmed", "approved"}
    assert filings.annual_return_fee() == Decimal("12.34")
    assert Entity.objects.count() == 20 and Address.objects.exists()
