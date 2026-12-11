"""Settings for Ake Companies.

Everything that differs between a laptop and Azure is read from environment
variables (see .env.example). No secrets live in this file.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    value = os.environ.get(name)
    return default if value is None or value == "" else value


def env_bool(name, default=False):
    return str(env(name, str(default))).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


# "development" on a laptop, "production" on Azure.
ENVIRONMENT = env("APP_ENVIRONMENT", "production").lower()
IS_PRODUCTION = ENVIRONMENT == "production"

DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (see .env.example).")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# --- Sign-in -----------------------------------------------------------------
# Development sign-in: pick a seeded test user, no password. Never in production.
DEV_LOGIN_ENABLED = env_bool("DEV_LOGIN_ENABLED", False)
if IS_PRODUCTION and (DEV_LOGIN_ENABLED or DEBUG):
    raise ImproperlyConfigured(
        "DEV_LOGIN_ENABLED and DJANGO_DEBUG must both be off when APP_ENVIRONMENT=production."
    )

# Microsoft Entra ID (single tenant, OpenID Connect). Off until Orijhan supplies settings.
ENTRA_ENABLED = env_bool("ENTRA_ENABLED", False)
ENTRA_TENANT_ID = env("ENTRA_TENANT_ID", "")
ENTRA_CLIENT_ID = env("ENTRA_CLIENT_ID", "")
ENTRA_CLIENT_SECRET = env("ENTRA_CLIENT_SECRET", "")
if ENTRA_ENABLED and not (ENTRA_TENANT_ID and ENTRA_CLIENT_ID and ENTRA_CLIENT_SECRET):
    raise ImproperlyConfigured(
        "ENTRA_ENABLED is on, so ENTRA_TENANT_ID, ENTRA_CLIENT_ID and "
        "ENTRA_CLIENT_SECRET are required."
    )

# The first Administrator. When this person signs in they are given the
# Administrator role automatically (and that is written to the audit log).
FIRST_ADMIN_EMAIL = env("FIRST_ADMIN_EMAIL", "").strip().lower()

# Who can open a company page. Client managers see the full list but only the
# pages of companies they manage. Set to true to let them open every page.
CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES = env_bool("CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES", False)

# --- n8n connection ---------------------------------------------------------
# n8n sends this secret in the X-Ake-Secret header when it posts register
# snapshots or filing results. With no secret set, those endpoints refuse everything.
N8N_SHARED_SECRET = env("N8N_SHARED_SECRET", "")
if IS_PRODUCTION and N8N_SHARED_SECRET and len(N8N_SHARED_SECRET) < 32:
    raise ImproperlyConfigured("N8N_SHARED_SECRET must be at least 32 characters in production.")
# Requests allowed per minute from one address, and wrong-secret attempts before a lock-out.
API_RATE_LIMIT_PER_MINUTE = int(env("API_RATE_LIMIT_PER_MINUTE", "600"))
API_FAILED_ATTEMPTS_PER_MINUTE = int(env("API_FAILED_ATTEMPTS_PER_MINUTE", "10"))

# --- filing ------------------------------------------------------------------
# This app never files anything itself. Until the n8n filing workflow exists,
# "Request filing" refuses and says the filing connection isn't set up.
# For development only, this switch lets a filing request be made and a made-up
# result be given, so the steps after it can be tried. Never in production.
FILING_SIMULATION_ENABLED = env_bool("FILING_SIMULATION_ENABLED", False)
if IS_PRODUCTION and FILING_SIMULATION_ENABLED:
    raise ImproperlyConfigured("FILING_SIMULATION_ENABLED must be false in production.")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "audit",
    "registry",
]
if ENTRA_ENABLED:
    INSTALLED_APPS.append("mozilla_django_oidc")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.RequireSignInAndRoleMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.access",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DATABASE_NAME", "ake_companies"),
        "USER": env("DATABASE_USER", "ake"),
        "PASSWORD": env("DATABASE_PASSWORD", ""),
        "HOST": env("DATABASE_HOST", "localhost"),
        "PORT": env("DATABASE_PORT", "5432"),
        "OPTIONS": {"sslmode": env("DATABASE_SSLMODE", "prefer")},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
FORMS_URLFIELD_ASSUME_HTTPS = True

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
if ENTRA_ENABLED:
    AUTHENTICATION_BACKENDS.insert(0, "accounts.entra.EntraBackend")
    _authority = f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}"
    OIDC_RP_CLIENT_ID = ENTRA_CLIENT_ID
    OIDC_RP_CLIENT_SECRET = ENTRA_CLIENT_SECRET
    OIDC_RP_SIGN_ALGO = "RS256"
    OIDC_RP_SCOPES = "openid email profile"
    OIDC_OP_AUTHORIZATION_ENDPOINT = f"{_authority}/oauth2/v2.0/authorize"
    OIDC_OP_TOKEN_ENDPOINT = f"{_authority}/oauth2/v2.0/token"
    OIDC_OP_JWKS_ENDPOINT = f"{_authority}/discovery/v2.0/keys"
    OIDC_OP_USER_ENDPOINT = "https://graph.microsoft.com/oidc/userinfo"
    OIDC_CREATE_USER = True

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "company-list"
LOGOUT_REDIRECT_URL = "login"
LOGIN_REDIRECT_URL_FAILURE = "login"

# --- New Zealand -------------------------------------------------------------
LANGUAGE_CODE = "en-nz"
TIME_ZONE = "Pacific/Auckland"
USE_I18N = False
USE_TZ = True
DATE_FORMAT = "d/m/Y"
DATETIME_FORMAT = "d/m/Y H:i"
SHORT_DATE_FORMAT = "d/m/Y"
SHORT_DATETIME_FORMAT = "d/m/Y H:i"

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# --- Security ----------------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 10  # ten hours
SESSION_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
if IS_PRODUCTION:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30

# Logs go to the console. Request bodies and form values are never logged, so
# restricted personal information can't reach the logs that way.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
