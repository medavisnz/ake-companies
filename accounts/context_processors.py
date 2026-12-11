from django.conf import settings

from . import access


def access(request, _access=access):
    user = request.user
    return {
        "can_edit_records": _access.can_edit_records(user),
        "can_see_restricted_info": _access.can_see_restricted_info(user),
        "can_view_audit_log": _access.can_view_audit_log(user),
        "can_manage_users": _access.can_manage_users(user),
        "can_open_any_company": _access.can_open_any_company(user),
        "can_change_settings": _access.can_change_settings(user),
        "can_view_register_overview": _access.can_view_register_overview(user),
        "is_development": not settings.IS_PRODUCTION,
    }
