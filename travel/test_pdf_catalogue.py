"""Run all imported catalogue PDFs through the real renderer in CI.

The test database is populated from the same fixtures/importer used on Render.
No live image searches are allowed. This detects broken PDFs for every
published fixture package, not just a couple of handpicked samples.
"""
import re
import math
from travel.compact_pdf import CompactBrochure
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from travel.models import Package, SiteSettings
from travel.cinematic_pdf import build_cinematic_pdf, verified_route_photos, matched_photo
from travel.pdf_photo_picker import TourPhotoPicker


@override_settings(SECURE_SSL_REDIRECT=False)
class WholeCataloguePdfAudit(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("import_flamingo_domestic_private", min_records=60, verbosity=0)
        call_command("import_group_tours", verbosity=0)
        cls.site = SiteSettings.get()

    def test_all_published_imported_tours_have_valid_pdfs(self):
        seen = 0
        problems = []
        empty_photo_pools = []
        incomplete_photo_pages = []
        pages_without_photo = []
        categories = {}
        with patch("travel.pdf_photo_picker.TourPhotoPicker._commons_photo", return_value=None), \
             patch("travel.pdf_photo_picker.fetch_trusted_photo", return_value=None):
            packages = Package.objects.filter(is_active=True).select_related("destination")
            for pkg in packages.iterator():
                seen += 1
                category = str(pkg.tour_type)
                categories[category] = categories.get(category, 0) + 1
                try:
                    eligible = verified_route_photos(pkg)
                    picker = TourPhotoPicker(pkg, eligible)
                    if not picker.candidates:
                        empty_photo_pools.append(pkg.slug)
                    expected_pages = 8 + min(7, max(1, math.ceil(pkg.itinerary.count() / 4)))
                    cover, _credit = matched_photo(pkg)
                    count = len(picker.candidates)
                    if cover and picker._fingerprint(cover) not in picker.seen:
                        count += 1
                    if count < expected_pages:
                        incomplete_photo_pages.append((pkg.slug, expected_pages - count))
                    # Source photos must come only from the reviewed route
                    # collection; no other unreviewed photos may be used.
                    allowed = {str(path) for path, _ in eligible}
                    for photo in picker.candidates:
                        if str(photo["path"]) not in allowed:
                            problems.append(pkg.slug + ": unapproved picture")
                    brochure = CompactBrochure(pkg, self.site)
                    observed = []
                    original = brochure.scenic_footer
                    def capture():
                        observed.append(brochure._page_photo)
                        original()
                    brochure.scenic_footer = capture
                    data = brochure.render()
                    missing = int(not brochure.photo) + sum(x is None for x in observed)
                    if missing:
                        pages_without_photo.append((pkg.slug, missing))
                    if picker.candidates and missing:
                        problems.append(pkg.slug + ": missing photo despite eligible route photos")
                    if not data.startswith(b"%PDF"):
                        problems.append(pkg.slug + ": no PDF signature")
                        continue
                    n_pages = len(re.findall(rb"/Type\s*/Page\b", data))
                    if not (1 <= n_pages <= 15):
                        problems.append(pkg.slug + ": " + str(n_pages) + " pages")
                except Exception as exc:
                    problems.append(pkg.slug + ": " + type(exc).__name__ + ": " + str(exc)[:160])
        print("CATALOGUE_PDF_AUDIT categories=", categories, "pages_without_photo=", pages_without_photo, "packages_checked=", seen,
              "insufficient_approved_photos=", len(empty_photo_pools),
              "render_errors=", len(problems),
              "packages_needing_more_distinct_photos=", len(incomplete_photo_pages),
              "total_missing_distinct_photos=", sum(deficit for _slug, deficit in incomplete_photo_pages))
        if empty_photo_pools:
            print("CATALOGUE_PDF_NEEDS_PHOTOS", ",".join(empty_photo_pools[:140]))
        self.assertGreaterEqual(categories.get("group", 0), 27, "Group tours were not loaded")
        self.assertGreaterEqual(seen, 105, "Full imported tour catalogue was not loaded")
        self.assertFalse(problems, "PDF issues: " + "; ".join(problems[:20]))
