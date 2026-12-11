"""Database guards for tamper-evident records.

These rules live in the database itself, so they hold even if someone gets
around the application (for example with a database tool):

* NO DELETE on any table that holds records. Things are ended or archived.
* NO UPDATE either on the append-only tables: the audit log, the share ledger,
  the restricted-field history, the annual return month history, register
  snapshots and the holders of a holding.
* A filing can't be changed once its status is "lodged".
"""

from django.db import migrations

NO_DELETE = [
    "accounts_user",
    "accounts_roleassignment",
    "registry_entity",
    "registry_entityrole",
    "registry_person",
    "registry_officer",
    "registry_shareclass",
    "registry_holding",
    "registry_address",
    "registry_filing",
    "registry_deadlinerule",
    "registry_event",
    "registry_deadline",
    "registry_document",
    "registry_recordslocation",
    "registry_inboundmail",
    "registry_inspectionrequest",
    "registry_amlstatus",
    "registry_authoritylink",
    "registry_template",
]

APPEND_ONLY = [
    "audit_auditlog",
    "registry_sharetransaction",
    "registry_restrictedfieldhistory",
    "registry_annualreturnmonthchange",
    "registry_registersnapshot",
    "registry_holdingholder",
]

FUNCTIONS = """
CREATE FUNCTION ake_refuse_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Ake Companies: % is not allowed on table %. Records are ended or archived, never removed, and append-only records are never changed.', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION ake_refuse_change_to_lodged_filing() RETURNS trigger AS $$
BEGIN
    IF OLD.status = 'lodged' THEN
        RAISE EXCEPTION 'Ake Companies: a filing cannot be changed once it is lodged.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def forwards_sql():
    statements = [FUNCTIONS]
    for table in NO_DELETE + APPEND_ONLY:
        statements.append(
            f"CREATE TRIGGER ake_no_delete BEFORE DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ake_refuse_change();"
        )
        statements.append(
            f"CREATE TRIGGER ake_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION ake_refuse_change();"
        )
    for table in APPEND_ONLY:
        statements.append(
            f"CREATE TRIGGER ake_no_update BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ake_refuse_change();"
        )
    statements.append(
        "CREATE TRIGGER ake_lodged_is_final BEFORE UPDATE ON registry_filing "
        "FOR EACH ROW EXECUTE FUNCTION ake_refuse_change_to_lodged_filing();"
    )
    return "\n".join(statements)


def backwards_sql():
    statements = []
    for table in NO_DELETE + APPEND_ONLY:
        statements.append(f"DROP TRIGGER IF EXISTS ake_no_delete ON {table};")
        statements.append(f"DROP TRIGGER IF EXISTS ake_no_truncate ON {table};")
        statements.append(f"DROP TRIGGER IF EXISTS ake_no_update ON {table};")
    statements.append("DROP TRIGGER IF EXISTS ake_lodged_is_final ON registry_filing;")
    statements.append("DROP FUNCTION IF EXISTS ake_refuse_change();")
    statements.append("DROP FUNCTION IF EXISTS ake_refuse_change_to_lodged_filing();")
    return "\n".join(statements)


class Migration(migrations.Migration):
    dependencies = [
        ("registry", "0001_initial"),
        ("audit", "0001_initial"),
        ("accounts", "0001_initial"),
    ]

    operations = [migrations.RunSQL(forwards_sql(), backwards_sql())]
