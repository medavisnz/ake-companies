"""Load made-up test users and about 20 made-up companies.

Everything here is invented. No real company, person or address is used.
Safe to run more than once: it skips anything already loaded.
"""

import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from accounts.services import grant_role
from audit.services import end_record, record, save_new
from registry import register
from registry.models import (
    Address,
    AnnualReturnMonthChange,
    Entity,
    EntityRole,
    Filing,
    Holding,
    HoldingHolder,
    Officer,
    Person,
    ShareClass,
    ShareTransaction,
)

DOMAIN = "example.invalid"
DEV_USERS = [
    ("admin", "Test", "Administrator", [Role.ADMINISTRATOR]),
    ("cosec", "Test", "Company Secretarial", [Role.COMPANY_SECRETARIAL]),
    ("manager.whk", "Test", "Client Manager (Whakatāne)", [Role.CLIENT_MANAGER]),
    ("manager.krea", "Test", "Client Manager (KREA)", [Role.CLIENT_MANAGER]),
    ("approver", "Test", "Approver", [Role.APPROVER]),
    ("aml", "Test", "AML Officer", [Role.AML_OFFICER]),
    ("readonly", "Test", "Read-only", [Role.READ_ONLY]),
    ("norole", "Test", "No Role Yet", []),
]

NAMES = [
    "Kōwhai", "Pōhutukawa", "Tōtara", "Rimu", "Kauri", "Mānuka", "Harakeke", "Tūī",
    "Kererū", "Pīwakawaka", "Kōtuku", "Ruru", "Weka", "Takahē", "Kākāpō", "Whio",
    "Pūkeko", "Tīeke", "Korimako", "Hoiho",
]  # fmt: skip
SUFFIXES = ["Holdings", "Trading", "Properties", "Farms", "Builders"]
# Every mix of roles A, B and C, including none.
ROLE_MIXES = ["A", "B", "C", "AB", "AC", "BC", "ABC", ""]
# February to November only. December and January aren't seeded.
MONTHS = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
MADE_UP_AKE_ADDRESS = "Ake office (made-up address)\n1 Sample Street\nTestville 0000"


class Command(BaseCommand):
    help = "Load made-up test users and companies for development."

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.IS_PRODUCTION:
            raise CommandError("The seed command doesn't run in production.")
        users = self._users()
        created = self._companies(users)
        self._register_snapshots()
        self._returns_in_progress(users)
        self.stdout.write(self.style.SUCCESS(f"Seed complete. {created} companies added."))

    def _users(self):
        users = {}
        for username, first, last, roles in DEV_USERS:
            user, _ = User.objects.get_or_create(
                username=f"dev.{username}",
                defaults={
                    "first_name": first,
                    "last_name": last,
                    "email": f"{username}@{DOMAIN}",
                    "is_dev_user": True,
                },
            )
            if user.has_usable_password():
                user.set_unusable_password()
                user.save(update_fields=["password"])
            for role in roles:
                grant_role(user, role, actor=None, reason="Seeded development user.")
            users[username] = user
        return users

    def _companies(self, users):
        today = timezone.localdate()
        created = 0
        for i, name in enumerate(NAMES):
            number = str(9000001 + i)
            if Entity.objects.filter(company_number=number).exists():
                continue
            created += 1
            krea = i % 2 == 1
            month = MONTHS[i % len(MONTHS)]
            mix = ROLE_MIXES[i % len(ROLE_MIXES)]
            incorporated = datetime.date(2012 + i % 10, (i % 12) + 1, 10 + i % 15)
            if i == 13:  # one incorporated this year: no return due until next year
                incorporated = datetime.date(today.year, 2, 3)
            manager = None if i % 7 == 6 else users["manager.krea" if krea else "manager.whk"]
            entity = save_new(
                None,
                Entity(
                    name=f"{name} Test {SUFFIXES[i % len(SUFFIXES)]} Limited",
                    company_number=number,
                    nzbn=f"94290000{i + 17:05d}",
                    status=Entity.Status.REMOVED if i == 17 else Entity.Status.REGISTERED,
                    incorporation_date=incorporated,
                    annual_return_month=month,
                    office=Entity.Office.KREA if krea else Entity.Office.WHAKATANE,
                    client_manager=manager,
                    notes="Made-up company for testing.",
                ),
            )
            AnnualReturnMonthChange.objects.create(
                entity=entity, new_month=month, reason="Seeded made-up data."
            )
            start = incorporated + datetime.timedelta(days=30)
            for letter in mix:
                save_new(None, EntityRole(entity=entity, role=letter, start_date=start))
            if i == 7:  # a company with no current role, but one that has ended
                save_new(
                    None,
                    EntityRole(
                        entity=entity,
                        role="B",
                        start_date=start,
                        end_date=start + datetime.timedelta(days=700),
                        end_reason="Client moved its filing in-house (made-up).",
                    ),
                )
            self._addresses(entity, start, is_ake="A" in mix)
            self._people_and_shares(entity, i, start)
            # Most returns are lodged for the current year; a few are left overdue.
            lodged_year = today.year if (month < today.month and i % 6 != 4) else today.year - 1
            if lodged_year > incorporated.year:
                save_new(
                    None,
                    Filing(
                        entity=entity,
                        filing_type=Filing.FilingType.ANNUAL_RETURN,
                        period_year=lodged_year,
                        status=Filing.Status.LODGED,
                        lodgement_method=Filing.LodgementMethod.MANUAL,
                        lodged_on=datetime.date(lodged_year, month, 15),
                        mbie_reference=f"TEST-{number}-{lodged_year}",
                        notes="Made-up filing.",
                    ),
                )
            if i == 19:
                entity.archived_on = today
                entity.archive_reason = "No longer a client (made-up)."
                end_record(None, entity, entity.archive_reason, action="archive")
        return created

    def _returns_in_progress(self, users):
        """A made-up fee setting and three returns part-way through, one at each step."""
        from registry import filings
        from registry.models import AppSetting

        if not AppSetting.objects.filter(key=AppSetting.ANNUAL_RETURN_FEE).exists():
            save_new(
                None,
                AppSetting(key=AppSetting.ANNUAL_RETURN_FEE, value="12.34"),
                reason="Made-up fee for testing. Not the real fee.",
            )
        cosec, approver = users["cosec"], users["approver"]
        link = f"https://{DOMAIN}/fyi/made-up-document"
        # (company, how far through): pack sent / client confirmed / approved
        for i, step in [(4, 1), (10, 2), (16, 3)]:
            entity = Entity.objects.filter(company_number=str(9000001 + i)).first()
            if entity is None or entity.filings.exclude(status=Filing.Status.LODGED).exists():
                continue
            year = timezone.localdate().year
            if filings.open_return(entity, year):
                continue
            if not entity.roles.filter(role="B", end_date__isnull=True).exists():
                save_new(
                    None,
                    EntityRole(entity=entity, role="B", start_date=datetime.date(year, 1, 1)),
                )
            filing = filings.start_return(cosec, entity, year)
            filings.set_pack_status(cosec, filing, Filing.PackStatus.SENT)
            if step >= 2:
                filings.record_client_confirmation(
                    cosec, filing, timezone.localdate(), Filing.ConfirmationMethod.EMAIL, link
                )
            if step >= 3 and not filings.approval_blockers(filing, approver):
                filings.approve(approver, filing)

    def _register_snapshots(self):
        """Made-up register snapshots, loaded the same way n8n's will arrive.

        Most agree with the company's record. A few differ on purpose so the
        Passed/Mismatch view, change events and the unmatched list have
        something to show. One company gets none ("never checked").
        """
        first = datetime.datetime(2026, 12, 2, 2, 30, tzinfo=datetime.UTC)
        second = datetime.datetime(2026, 12, 9, 2, 30, tzinfo=datetime.UTC)
        for i in range(len(NAMES)):
            entity = Entity.objects.filter(company_number=str(9000001 + i)).first()
            if entity is None or i in (11, 19):
                continue
            agreed = snapshot_from_record(entity, first)
            latest = snapshot_from_record(entity, second)
            if i == 2:  # the register shows a different registered office
                latest["registered_address"] = "99 Different Street, Testville, 0000"
            if i == 5:  # a different return month and name, already there at the first check
                for payload in (agreed, latest):
                    payload["annual_return_month"] = "October"
                    payload["legal_name"] = entity.name.upper().replace("LIMITED", "(2020) LIMITED")
            if i == 8:  # a director added on the register that Ake's record doesn't explain
                latest["directors_count"] += 1
            register.ingest(agreed)
            register.ingest(latest)
        for n, name in enumerate(["RĀTĀ TEST UNKNOWN LIMITED", "MIRO TEST UNLINKED LIMITED"]):
            register.ingest(
                {
                    "nzbn": f"94290000999{n:02d}",
                    "company_number": str(9900001 + n),
                    "legal_name": name,
                    "entity_status": "Registered",
                    "registration_date": "2019-06-01",
                    "registered_address": "5 Nowhere Road, Testville, 0000",
                    "annual_return_month": "June",
                    "directors_count": 1,
                    "shareholders_count": 1,
                    "total_shares": 100,
                    "checked_at": second.isoformat(),
                }
            )

    def _addresses(self, entity, start, is_ake):
        own = f"{entity.pk} Example Road\nTestville 0000"
        for address_type in Address.AddressType.values:
            use_ake = is_ake and address_type != Address.AddressType.ADDRESS_FOR_RECORDS
            save_new(
                None,
                Address(
                    entity=entity,
                    address_type=address_type,
                    address=MADE_UP_AKE_ADDRESS if use_ake else own,
                    is_ake_address=use_ake,
                    effective_from=start,
                ),
            )

    def _people_and_shares(self, entity, i, start):
        first_word = entity.name.split()[0]
        people = []
        for n, label in enumerate(["One", "Two"][: 1 + i % 2]):
            person = save_new(
                None,
                Person(
                    full_name=f"{first_word} Test Director {label}",
                    email=f"director{n + 1}.{entity.company_number}@{DOMAIN}",
                    date_of_birth=datetime.date(1960 + (i * 3 + n) % 35, 1 + (i + n) % 12, 1 + i),
                    residential_address=f"{10 + i + n} Made-up Lane\nTestville 0000",
                    identity_details="Made-up identity check for testing.",
                ),
            )
            people.append(person)
            save_new(None, Officer(entity=entity, person=person, appointed_on=start))
        share_class = save_new(None, ShareClass(entity=entity, name="Ordinary"))
        per_holder = 100 // len(people)
        for person in people:
            holding = Holding(entity=entity, share_class=share_class, start_date=start)
            holding.save()
            HoldingHolder.objects.create(holding=holding, person=person)
            record(None, "create", holding, {}, {"Holders": holding.holder_names()})
            save_new(
                None,
                ShareTransaction(
                    entity=entity,
                    holding=holding,
                    # Some companies start from an opening balance, others from the issue.
                    transaction_type=(
                        ShareTransaction.Type.OPENING_BALANCE
                        if i % 3 == 0
                        else ShareTransaction.Type.ISSUE
                    ),
                    quantity=per_holder,
                    transaction_date=start,
                ),
            )


def snapshot_from_record(entity, checked_at):
    """A made-up register snapshot that agrees with the company's own record."""
    today = timezone.localdate()
    registered = entity.addresses.filter(
        address_type=Address.AddressType.REGISTERED_OFFICE, effective_to__isnull=True
    ).first()
    holdings = [h for h in entity.holdings.all() if h.end_date is None]
    lodged = (
        entity.filings.filter(
            filing_type=Filing.FilingType.ANNUAL_RETURN, status=Filing.Status.LODGED
        )
        .order_by("-period_year")
        .first()
    )
    payload = {
        "nzbn": entity.nzbn,
        "company_number": entity.company_number,
        "legal_name": entity.name.upper(),
        "trading_names": [],
        "entity_type": "NZ Limited Company",
        "entity_type_code": "LTD",
        "entity_status": entity.get_status_display(),
        "registration_date": entity.incorporation_date.isoformat(),
        "gst_number": "",
        "registered_address": ", ".join(registered.address.splitlines()) if registered else "",
        "annual_return_month": entity.get_annual_return_month_display(),
        "directors_count": entity.officers.filter(ceased_on__isnull=True).count(),
        "shareholders_count": len(holdings),
        "total_shares": sum(h.quantity() for h in holdings),
        "companies_office_url": f"https://example.invalid/companies/{entity.company_number}",
        "checked_at": checked_at.isoformat(),
    }
    if lodged:
        month = entity.annual_return_month or today.month
        payload["annual_return_last_filed"] = datetime.date(
            lodged.period_year, month, 15
        ).isoformat()
    return payload
