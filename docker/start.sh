#!/bin/sh
# Starts the app inside its container: update the database, then serve.
set -e
python manage.py migrate --noinput
if [ "$APP_ENVIRONMENT" = "development" ]; then
    # Made-up companies and test users. Safe to run every time.
    python manage.py seed_demo
fi
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -
