"""Load register snapshot files, exactly as if n8n had posted them.

For development and testing. Example:

    python manage.py load_register_snapshots fixtures/register-snapshot-example.json

This never contacts the Companies Register. It only reads the files you name.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from registry import register


class Command(BaseCommand):
    help = "Load register snapshot JSON files (one company per file)."

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+", type=Path)

    def handle(self, *args, files, **options):
        for path in files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                snapshot, created = register.ingest(payload)
            except (OSError, ValueError) as problem:
                raise CommandError(f"{path}: {problem}") from problem
            matched = "matched a company" if snapshot.entity_id else "no matching company"
            state = "stored" if created else "already stored"
            self.stdout.write(f"{path}: {state}, {matched}.")
