from django import template

register = template.Library()


@register.filter
def nzdate(value):
    """dd/mm/yyyy, or a dash when there is no date."""
    return value.strftime("%d/%m/%Y") if value else "–"


@register.filter
def nzdatetime(value):
    from django.utils import timezone

    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M") if value else "–"
