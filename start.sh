#!/usr/bin/env bash
set -o errexit
python manage.py migrate --noinput
# Restore the owner account on a fresh database. Password material is supplied
# by Render as a salted Django password hash, never committed to Git.
if [ -n "${SAI_OWNER_PASSWORD_HASH:-}" ]; then
    python manage.py shell -c '
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.db import transaction

encoded = os.environ["SAI_OWNER_PASSWORD_HASH"]
hasher = identify_hasher(encoded)
if hasher.algorithm != "pbkdf2_sha256":
    raise ValueError("Invalid owner bootstrap password algorithm")
hasher.decode(encoded)
User = get_user_model()
with transaction.atomic():
    owner, created = User.objects.select_for_update().get_or_create(
        username="admin",
        defaults={"password": encoded, "is_staff": True,
                  "is_superuser": True, "is_active": True},
    )
    if not created and os.environ.get("SAI_RESET_OWNER_PASSWORD") == "1":
        owner.password = encoded
        owner.is_staff = True
        owner.is_superuser = True
        owner.is_active = True
        owner.save(update_fields=["password", "is_staff", "is_superuser", "is_active"])
    print("Owner admin account initialized" if created else "Owner admin account checked")
'
fi
python manage.py check_sms_delivery
python manage.py generate_demo
python manage.py import_flamingo_domestic_private --min-records 60
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --timeout 90 --workers 1
