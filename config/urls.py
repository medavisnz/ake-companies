from django.conf import settings
from django.urls import include, path

urlpatterns = [
    path("", include("accounts.urls")),
    path("", include("audit.urls")),
    path("", include("registry.urls")),
]

if settings.ENTRA_ENABLED:
    urlpatterns.append(path("oidc/", include("mozilla_django_oidc.urls")))
