"""When a company's next annual return is due.

The rule (agreed with Matt):
* a return is due each year by the end of the company's annual return month;
* no return is due in the calendar year the company was incorporated;
* once a year's return is lodged, the next one due is the following year's;
* if a return's month has passed with no return lodged, it shows as Overdue.
  It is NOT rolled forward: the earliest return never lodged is the one shown,
  so a missed earlier year is not hidden behind this year's date;
* where no lodged return is on record at all, the app can't tell what was
  missed before, so it starts from the current year.
"""

import calendar
import datetime
from dataclasses import dataclass

from django.utils import timezone

from .models import Entity


@dataclass(frozen=True)
class NextReturn:
    year: int
    due: datetime.date
    overdue: bool
    # How many returns are past their due date with nothing lodged (0 if none).
    outstanding: int = 0


def due_date(year, month):
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def return_expected(entity, year):
    """Is an annual return expected from this company for this year?"""
    if not entity.annual_return_month or entity.is_archived:
        return False
    if entity.status == Entity.Status.REMOVED:
        return False
    return not (entity.incorporation_date and year <= entity.incorporation_date.year)


def next_return(entity, last_lodged_year=None, today=None):
    """Returns a NextReturn, or None when no return is expected."""
    today = today or timezone.localdate()
    month = entity.annual_return_month
    if not month or entity.is_archived or entity.status == Entity.Status.REMOVED:
        return None
    year = last_lodged_year + 1 if last_lodged_year else today.year
    if entity.incorporation_date and year <= entity.incorporation_date.year:
        year = entity.incorporation_date.year + 1
    due = due_date(year, month)
    outstanding = sum(1 for y in range(year, today.year + 1) if due_date(y, month) < today)
    return NextReturn(year=year, due=due, overdue=due < today, outstanding=outstanding)
