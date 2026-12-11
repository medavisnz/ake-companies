from django.urls import path

from . import api, register_views, views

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
