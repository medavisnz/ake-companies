"""When a company's next annual return is due.

The rule (agreed with Matt):
* a return is due each year by the end of the company's annual return month;
* no return is due in the calendar year the company was incorporated;
* once this year's return is lodged, the next one is next year's;
* if this year's month has passed with no return lodged, it shows as Overdue.
  It is NOT rolled forward to next year.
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


def next_return(entity, last_lodged_year=None, today=None):
    """Returns a NextReturn, or None when no return is expected."""
    today = today or timezone.localdate()
    month = entity.annual_return_month
    if not month or entity.is_archived or entity.status == Entity.Status.REMOVED:
        return None
    year = today.year
    if last_lodged_year and last_lodged_year >= year:
        year = last_lodged_year + 1
    if entity.incorporation_date and year <= entity.incorporation_date.year:
        year = entity.incorporation_date.year + 1
    due = datetime.date(year, month, calendar.monthrange(year, month)[1])
    return NextReturn(year=year, due=due, overdue=due < today)
