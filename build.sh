#!/usr/bin/env bash
set -o errexit
pip install -r requirements.txt pypdf
python scripts/fetch_pdf_scenic_photos.py
python -m compileall -q travel/cinematic_pdf.py travel/pdf_photo_picker.py travel/pdf_scenic_library.py travel/compact_pdf.py
python manage.py check
python manage.py test travel.test_pdf_manager travel.test_pdf_catalogue --noinput
python manage.py collectstatic --noinput
