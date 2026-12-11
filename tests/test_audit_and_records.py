"""Audit log, restricted fields, no hard deletes, and the database guards."""

import datetime

import pytest
from django.db import IntegrityError, connection, transaction
from django.urls import get_resolver

from accounts.models import Role, RoleAssignment
from audit.models import AuditLog
from audit.services import save_changes, save_new
from registry.models import (
    Entity,
    Filing,
    Holding,
    Person,
    RestrictedFieldHistory,
    ShareTransaction,
)

from .conftest import SECRET_STRINGS


def refused(sql, params=()):
    """True if the database itself refuses the statement."""
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)
    except IntegrityError:
        return True
    return False


# --- audit log ---------------------------------------------------------------------


def test_creating_a_company_writes_an_audit_entry(login, users):
    client = login(Role.COMPANY_SECRETARIAL)
    response = client.post(
        "/companies/add/",
        {
            "name": "Rimu Test Farms Limited",
            "entity_type": "company",
            "company_number": "9000099",
            "status": "registered",
            "office": "krea",
            "annual_return_month": "6",
        },
    )
    assert response.status_code == 302
    entity = Entity.objects.get(company_number="9000099")
    assert entity.client_manager is None  # the client manager can be left unassigned
    entry = AuditLog.objects.get(object_type="entity", object_id=entity.pk)
    assert entry.action == "create"
    assert entry.actor == users[Role.COMPANY_SECRETARIAL]
    assert entry.after["Name"] == "Rimu Test Farms Limited"
    assert entry.before == {}


def test_editing_a_company_records_who_when_before_and_after(login, users, company):
    client = login(Role.ADMINISTRATOR)
    response = client.post(
        f"/companies/{company.pk}/edit/",
        {
            "name": "Kōwhai Test Holdings (Renamed) Limited",
            "entity_type": "company",
            "company_number": company.company_number,
            "nzbn": company.nzbn,
            "status": "registered",
            "office": "whakatane",
            "annual_return_month": "5",
            "client_manager": company.client_manager_id,
            "incorporation_date": "2020-02-14",
        },
    )
    assert response.status_code == 302
    entry = AuditLog.objects.filter(entity=company, action="update").get()
    assert entry.actor == users[Role.ADMINISTRATOR]
    assert entry.at is not None
    assert entry.before == {"Name": "Kōwhai Test Holdings Limited"}
    assert entry.after == {"Name": "Kōwhai Test Holdings (Renamed) Limited"}
    # It shows on the audit screen and on the company page.
    assert "(Renamed)" in client.get("/audit-log/").content.decode()
    assert "Audit history" in client.get(f"/companies/{company.pk}/").content.decode()


def test_saving_with_no_change_writes_nothing(company):
    before = AuditLog.objects.count()
    assert save_changes(None, company) is None
    assert AuditLog.objects.count() == before


def test_audit_log_filters(login, company, person):
    client = login(Role.ADMINISTRATOR)
    body = client.get(f"/audit-log/?company={company.pk}&action=create").content.decode()
    assert company.name in body
    assert "No entries." in client.get("/audit-log/?q=nothing-matches-this").content.decode()


def test_audit_entries_cannot_be_changed_or_removed(company):
    entry = AuditLog.objects.first()
    # Not through the application...
    entry.reason = "tampered"
    with pytest.raises(RuntimeError):
        entry.save()
    with pytest.raises(RuntimeError):
        entry.delete()
    # ...and not by going straight to the database.
    assert refused("UPDATE audit_auditlog SET reason = 'tampered' WHERE id = %s", [entry.pk])
    assert refused("DELETE FROM audit_auditlog WHERE id = %s", [entry.pk])
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditLog.objects.filter(pk=entry.pk).delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditLog.objects.filter(pk=entry.pk).update(reason="tampered")


def test_there_is_no_page_for_changing_or_deleting_audit_entries_or_anything_else():
    routes = [
        str(pattern.pattern)
        for group in get_resolver().url_patterns
        for pattern in getattr(group, "url_patterns", [group])
    ]
    assert [route for route in routes if "audit" in route] == ["audit-log/"]
    assert not [route for route in routes if "delete" in route or "remove" in route]


# --- restricted personal information --------------------------------------------------


def test_restricted_fields_never_reach_the_audit_log(login, users, person):
    client = login(Role.COMPANY_SECRETARIAL)
    response = client.post(
        f"/people/{person.pk}/edit/",
        {
            "kind": "individual",
            "full_name": "Tester Madeup Director",
            "date_of_birth": "1971-03-09",
            "residential_address": "7 Another Made-up Way",
            "identity_details": "Made-up passport ZZ998877",
        },
    )
    assert response.status_code == 302
    entry = AuditLog.objects.filter(object_type="person", action="update").get()
    # The entry names the field that changed, with no values.
    assert entry.restricted_fields_changed == ["Residential address"]
    assert entry.before == {} and entry.after == {}
    everything = " ".join(
        f"{e.before} {e.after} {e.reason} {e.object_label} {e.restricted_fields_changed}"
        for e in AuditLog.objects.all()
    )
    assert not any(secret in everything for secret in SECRET_STRINGS + ["7 Another Made-up Way"])
    # The values are kept in the separate restricted history.
    change = RestrictedFieldHistory.objects.filter(person=person).first()
    assert (change.old_value, change.new_value) == (
        "42 Hidden Made-up Crescent",
        "7 Another Made-up Way",
    )
    assert change.changed_by == users[Role.COMPANY_SECRETARIAL]
    assert "Made-up" not in str(change) and "Made-up" not in repr(change)


def test_restricted_history_is_append_only(person):
    change = RestrictedFieldHistory.objects.filter(person=person).first()
    assert refused(
        "UPDATE registry_restrictedfieldhistory SET new_value = 'x' WHERE id = %s", [change.pk]
    )
    assert refused("DELETE FROM registry_restrictedfieldhistory WHERE id = %s", [change.pk])


def test_restricted_values_are_not_in_error_text(person):
    assert not any(secret in f"{person!r} {person}" for secret in SECRET_STRINGS)


# --- nothing is hard-deleted -----------------------------------------------------------


def test_the_database_refuses_to_delete_records(company, person, users):
    officer = company.officers.first()
    assignment = RoleAssignment.objects.first()
    for table, pk in [
        ("registry_officer", officer.pk),
        ("registry_address", company.addresses.first().pk),
        ("registry_entityrole", company.roles.first().pk),
        ("registry_person", person.pk),
        ("registry_entity", company.pk),
        ("accounts_roleassignment", assignment.pk),
        ("accounts_user", users["norole"].pk),
    ]:
        assert refused(f"DELETE FROM {table} WHERE id = %s", [pk]), table
    with pytest.raises(IntegrityError), transaction.atomic():
        officer.delete()


def test_every_records_table_is_guarded_against_delete_and_truncate(db):
    from django.apps import apps

    tables = {
        model._meta.db_table
        for app in ("accounts", "audit", "registry")
        for model in apps.get_app_config(app).get_models()
    }
    for trigger in ("ake_no_delete", "ake_no_truncate"):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                "WHERE t.tgname = %s",
                [trigger],
            )
            assert {row[0] for row in cursor.fetchall()} == tables, trigger


def test_ending_asks_for_a_date_and_a_reason(login, company):
    client = login(Role.COMPANY_SECRETARIAL)
    role = company.roles.first()
    url = f"/companies/{company.pk}/role/{role.pk}/end/"
    assert client.post(url, {"date": "2026-11-30", "reason": ""}).status_code == 200
    assert client.post(url, {"date": "", "reason": "Left"}).status_code == 200
    role.refresh_from_db()
    assert role.end_date is None
    assert client.post(url, {"date": "2026-11-30", "reason": "Client left"}).status_code == 302
    role.refresh_from_db()
    assert (role.end_date, role.end_reason) == (datetime.date(2026, 11, 30), "Client left")
    entry = AuditLog.objects.filter(object_type="entityrole", action="end").get()
    assert entry.reason == "Client left"
    assert entry.after["End date"] == "30/11/2026"


def test_archiving_a_company_keeps_it(login, company):
    client = login(Role.ADMINISTRATOR)
    url = f"/companies/{company.pk}/archive/"
    assert client.post(url, {"date": "2026-12-01", "reason": ""}).status_code == 200
    assert (
        client.post(url, {"date": "2026-12-01", "reason": "No longer a client"}).status_code == 302
    )
    company.refresh_from_db()
    assert company.is_archived
    assert AuditLog.objects.filter(entity=company, action="archive").count() == 1
    assert company.name not in client.get("/").content.decode()
    assert company.name in client.get("/?show=archived").content.decode()


# --- share ledger and filings -----------------------------------------------------------


@pytest.fixture
def holdings(login, company, person):
    client = login(Role.COMPANY_SECRETARIAL)
    client.post(f"/companies/{company.pk}/share-class/add/", {"name": "Ordinary"})
    share_class = company.share_classes.get()
    other = save_new(None, Person(full_name="Second Madeup Holder"))
    for holder, kind in [(person, "opening_balance"), (other, "issue")]:
        response = client.post(
            f"/companies/{company.pk}/holding/add/",
            {
                "share_class": share_class.pk,
                "holders": [holder.pk],
                "start_date": "2021-01-01",
                "opening_type": kind,
                "opening_quantity": "50",
            },
        )
        assert response.status_code == 302
    return client, list(Holding.objects.filter(entity=company).order_by("id"))


def test_holding_can_start_from_an_opening_balance(holdings, company):
    _, (first, second) = holdings
    assert first.transactions.get().transaction_type == ShareTransaction.Type.OPENING_BALANCE
    assert second.transactions.get().transaction_type == ShareTransaction.Type.ISSUE
    assert first.quantity() == 50
    assert AuditLog.objects.filter(entity=company, object_type="sharetransaction").count() == 2


def test_transfer_adds_both_sides_and_cannot_overdraw(holdings, company):
    client, (first, second) = holdings
    url = f"/companies/{company.pk}/share-ledger/add/"
    data = {
        "holding": first.pk,
        "transaction_type": "transfer_out",
        "transaction_date": "2026-06-01",
        "other_holding": second.pk,
    }
    assert client.post(url, {**data, "quantity": "80"}).status_code == 200  # more than held
    assert client.post(url, {**data, "quantity": "20"}).status_code == 302
    assert (first.quantity(), second.quantity()) == (30, 70)
    assert ShareTransaction.objects.filter(entity=company).count() == 4


def test_share_ledger_is_append_only(holdings):
    entry = ShareTransaction.objects.first()
    assert refused("UPDATE registry_sharetransaction SET quantity = 1 WHERE id = %s", [entry.pk])
    assert refused("DELETE FROM registry_sharetransaction WHERE id = %s", [entry.pk])


def test_holding_with_shares_cannot_be_ended(holdings, company):
    client, (first, _) = holdings
    url = f"/companies/{company.pk}/holding/{first.pk}/end/"
    assert client.post(url, {"date": "2026-06-01", "reason": "Sold"}).status_code == 200
    first.refresh_from_db()
    assert first.end_date is None


def test_a_filing_cannot_be_changed_once_lodged(company):
    filing = Filing.objects.create(
        entity=company, filing_type=Filing.FilingType.ANNUAL_RETURN, period_year=2026
    )
    filing.notes = "Still a draft, so this is fine."
    filing.save()
    filing.status = Filing.Status.LODGED
    filing.save()
    assert refused("UPDATE registry_filing SET notes = 'changed' WHERE id = %s", [filing.pk])
    assert refused("UPDATE registry_filing SET status = 'draft' WHERE id = %s", [filing.pk])
