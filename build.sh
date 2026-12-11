#!/usr/bin/env bash
set -o errexit
pip install -r requirements.txt
python -m compileall -q travel/cinematic_pdf.py
python manage.py check
python manage.py test travel.test_pdf_manager travel.test_pdf_catalogue --noinput
python manage.py collectstatic --noinput
