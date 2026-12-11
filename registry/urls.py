from django.urls import path

from . import api, filing_views, register_views, views

urlpatterns = [
    path("", views.company_list, name="company-list"),
    path("companies/add/", views.company_create, name="company-create"),
    path("companies/<int:pk>/", views.company_detail, name="company-detail"),
    path("companies/<int:pk>/edit/", views.company_edit, name="company-edit"),
    path("companies/<int:pk>/archive/", views.company_archive, name="company-archive"),
    path("companies/<int:pk>/holding/add/", views.holding_create, name="holding-create"),
    path(
        "companies/<int:pk>/share-ledger/add/",
        views.share_transaction_create,
        name="share-transaction-create",
    ),
    path("companies/<int:pk>/register/", register_views.register_check, name="register-check"),
    path(
        "companies/<int:pk>/register/accept/<slug:field>/",
        register_views.register_accept,
        name="register-accept",
    ),
    path(
        "companies/<int:pk>/register/our-record-is-right/<slug:field>/",
        register_views.register_dispute,
        name="register-dispute",
    ),
    path(
        "companies/<int:pk>/events/<int:event_pk>/close/",
        register_views.event_close,
        name="event-close",
    ),
    path("register/", register_views.register_overview, name="register-overview"),
    path(
        "register/unmatched/<str:nzbn>/link/",
        register_views.unmatched_link,
        name="unmatched-link",
    ),
    path(
        "register/unmatched/<str:nzbn>/create/",
        register_views.unmatched_create,
        name="unmatched-create",
    ),
    path(
        "register/unmatched/<str:nzbn>/ignore/",
        register_views.unmatched_ignore,
        name="unmatched-ignore",
    ),
    path("register/ignored/<int:ignored_pk>/stop/", register_views.ignored_end, name="ignored-end"),
    path("annual-returns/", filing_views.due_list, name="due-list"),
    path(
        "companies/<int:pk>/annual-return/reminder/",
        filing_views.reminder_toggle,
        name="reminder-toggle",
    ),
    path("companies/<int:pk>/annual-return/start/", filing_views.return_start, name="return-start"),
    path("filings/<int:pk>/", filing_views.filing_detail, name="filing-detail"),
    path("filings/<int:pk>/pack/", filing_views.filing_pack, name="filing-pack"),
    path(
        "filings/<int:pk>/client-confirmation/", filing_views.filing_confirm, name="filing-confirm"
    ),
    path("filings/<int:pk>/approve/", filing_views.filing_approve, name="filing-approve"),
    path(
        "filings/<int:pk>/lodged-manually/",
        filing_views.filing_lodge_manual,
        name="filing-lodge-manual",
    ),
    path(
        "filings/<int:pk>/filed-outside-ake/",
        filing_views.filing_lodged_outside,
        name="filing-lodged-outside",
    ),
    path("filings/<int:pk>/request-filing/", filing_views.filing_request, name="filing-request"),
    path("filings/<int:pk>/simulate/", filing_views.filing_simulate, name="filing-simulate"),
    path("filings/<int:pk>/cancel/", filing_views.filing_cancel, name="filing-cancel"),
    path("settings/", filing_views.app_settings, name="app-settings"),
    path("api/filing-result", api.filing_result, name="api-filing-result"),
    path(
        "api/ingest/register-snapshot",
        api.ingest_register_snapshot,
        name="api-ingest-register-snapshot",
    ),
    path("companies/<int:pk>/<slug:kind>/add/", views.child_create, name="child-create"),
    path(
        "companies/<int:pk>/<slug:kind>/<int:child_pk>/edit/",
        views.child_edit,
        name="child-edit",
    ),
    path("companies/<int:pk>/<slug:kind>/<int:child_pk>/end/", views.child_end, name="child-end"),
    path("people/", views.person_list, name="person-list"),
    path("people/add/", views.person_create, name="person-create"),
    path("people/<int:pk>/", views.person_detail, name="person-detail"),
    path("people/<int:pk>/edit/", views.person_edit, name="person-edit"),
    path("people/<int:pk>/archive/", views.person_archive, name="person-archive"),
]
