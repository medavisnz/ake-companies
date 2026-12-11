"""Test set-up. Safe development defaults so the tests run with no .env file."""

import os

os.environ.setdefault("APP_ENVIRONMENT", "development")
os.environ.setdefault("DJANGO_SECRET_KEY", "tests-only-not-a-secret")
os.environ.setdefault("DJANGO_DEBUG", "false")
os.environ.setdefault("DEV_LOGIN_ENABLED", "true")
os.environ.setdefault("DATABASE_HOST", "localhost")
os.environ["ENTRA_ENABLED"] = "false"
os.environ["FIRST_ADMIN_EMAIL"] = ""
os.environ["CLIENT_MANAGERS_SEE_ALL_COMPANY_PAGES"] = "false"
