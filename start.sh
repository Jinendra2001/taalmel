#!/bin/sh
set -eu

python manage.py migrate --noinput
if [ "${TAALMEL_SEED_DEMO:-0}" = "1" ]; then
    if [ "${RENDER:-}" = "true" ] && [ -z "${TAALMEL_DEMO_PASSWORD:-}" ]; then
        echo "Set TAALMEL_DEMO_PASSWORD before seeding a hosted demo." >&2
        exit 1
    fi
    python manage.py seed_demo
fi

# One worker shares the small in-process request quota across all demo roles.
exec gunicorn taalmel.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 50
