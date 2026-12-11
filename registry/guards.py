"""SQL for the database guards, for migrations that add tables.

Every table that holds records gets the no-delete and no-truncate triggers.
Append-only tables also get the no-update trigger. The trigger function
itself is created in migrations/0002_database_guards.py.
"""

from django.db import migrations


def protect(no_delete=(), append_only=()):
    """A migration operation that adds the guard triggers to new tables."""
    forwards, backwards = [], []
    for table in [*no_delete, *append_only]:
        forwards.append(
            f"CREATE TRIGGER ake_no_delete BEFORE DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ake_refuse_change();"
        )
        forwards.append(
            f"CREATE TRIGGER ake_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION ake_refuse_change();"
        )
        backwards.append(f"DROP TRIGGER IF EXISTS ake_no_delete ON {table};")
        backwards.append(f"DROP TRIGGER IF EXISTS ake_no_truncate ON {table};")
    for table in append_only:
        forwards.append(
            f"CREATE TRIGGER ake_no_update BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ake_refuse_change();"
        )
        backwards.append(f"DROP TRIGGER IF EXISTS ake_no_update ON {table};")
    return migrations.RunSQL("\n".join(forwards), "\n".join(backwards))
