"""Run all imported catalogue PDFs through the real renderer in CI.

The test database is populated from the same fixtures/importer used on Render.
No live image searches are allowed. This detects broken PDFs for every
published fixture package, not just a couple of handpicked samples.
"""
import re
import math
import io
from pypdf import PdfReader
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
        depth_effect_covers = 0
        refreshed_covers = 0
        retained_covers = []
        lower_density = []
        import json
        from pathlib import Path
        from django.conf import settings
        reviewed = json.loads((Path(settings.BASE_DIR) / 'travel/data/pdf_cover_reviewed.json').read_text())
        reviewed_seen = set()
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
                    import os
                    review_output = os.environ.get("PDF_REVIEW_OUTPUT")
                    if review_output:
                        output = Path(review_output)
                        output.mkdir(parents=True, exist_ok=True)
                        (output / (pkg.slug + ".pdf")).write_bytes(data)
                    if str(brochure.photo) != str(brochure.previous_cover):
                        refreshed_covers += 1
                    else:
                        retained_covers.append(pkg.slug)
                    depth_effect_covers += int(brochure.cover_depth_applied)
                    # Weak urban panoramas must never fill interior pages when
                    # a better verified route photo is available, even on repeats.
                    tiers = {str(c["path"]): c.get("scenic_tier", 1)
                             for c in brochure.photo_picker.candidates}
                    if any(tier > 0 for tier in tiers.values()):
                        for path in observed:
                            if tiers.get(str(path)) == 0:
                                problems.append(pkg.slug + ": generic city panorama used instead of scenic photograph")
                    from travel.pdf_photo_picker import visually_reviewed_photos
                    visual_reviews = visually_reviewed_photos()
                    actual_photos = [brochure.photo, *observed]
                    for page_no, path in enumerate(actual_photos, 1):
                        if path and visual_reviews.get(Path(path).name, {}).get("tier") == -1:
                            problems.append(f"{pkg.slug}: rejected photograph on page {page_no}")
                    # One explicit line per actual rendered PDF, including every
                    # selected source file, for visual review and traceability.
                    print("SCENIC_PDF_REVIEW", pkg.slug,
                          "pages=", len(actual_photos),
                          "sources=", ",".join(Path(p).name if p else "MISSING" for p in actual_photos))
                    # Require a different source photograph on every page,
                    # even where the prior audit accepted a repeated photo.
                    signatures = set()
                    visual_signatures = []
                    for page_no, photo_path in enumerate(actual_photos, 1):
                        if not photo_path:
                            continue
                        sig = picker._fingerprint(photo_path)
                        visual = picker._visual_signature(photo_path)
                        same_visual = visual is not None and any(
                            (visual ^ previous).bit_count() <= 4
                            for previous in visual_signatures
                        )
                        if (sig and sig in signatures) or same_visual:
                            problems.append(f"{pkg.slug}: repeated photograph on page {page_no}")
                        if sig:
                            signatures.add(sig)
                        if visual is not None:
                            visual_signatures.append(visual)
                    missing = int(not brochure.photo) + sum(x is None for x in observed)
                    if missing:
                        pages_without_photo.append((pkg.slug, missing))
                    if missing:
                        problems.append(pkg.slug + ': missing route photograph on ' + str(missing) + ' pages')
                    if not data.startswith(b"%PDF"):
                        problems.append(pkg.slug + ": no PDF signature")
                        continue
                    reader = PdfReader(io.BytesIO(data))
                    n_pages = len(reader.pages)
                    from travel.pdf_cover_refresh import cover_index
                    if pkg.slug in reviewed:
                        reviewed_seen.add(pkg.slug)
                        if not brochure.photo or Path(brochure.photo).name != reviewed[pkg.slug]["file"]:
                            problems.append(pkg.slug + ": individually reviewed cover was not selected")
                    cover_city=cover_index().get(Path(brochure.photo).name, {}).get('city') if brochure.photo else None
                    if pkg.title.casefold() == 'kashmir with vaishnodevi' and cover_city not in ('Gulmarg','Pahalgam','Srinagar'):
                        problems.append(pkg.slug + ': Kashmir cover did not show a scenic Kashmir stop')
                    if 'mussoorie-nainital-corbett' in pkg.title.casefold() and cover_city not in ('Mussoorie','Nainital'):
                        problems.append(pkg.slug + ': Uttarakhand cover did not show a hill destination')
                    if brochure.photo and str(brochure.photo) not in allowed:
                        problems.append(pkg.slug + ': cover was not in verified route collection')
                    if brochure._photo_attributions and 'Photo credits.txt' not in reader.attachments:
                        problems.append(pkg.slug + ': attribution attachment missing')
                    if any('DESTINATION PHOTO CREDITS' in (page.extract_text() or '') or 'Licensed photography' in (page.extract_text() or '') for page in reader.pages):
                        problems.append(pkg.slug + ': visible attribution block remains')
                    embedded_photo_hashes = set()
                    import hashlib
                    for index, page in enumerate(reader.pages, 1):
                        resources = page["/Resources"].get_object()
                        images = resources.get("/XObject")
                        images = images.get_object() if images else {}
                        # Detect the true aspect-preserving photographic layer.
                        a,b = (2,3) if index == 1 else (35,17)
                        scenic = [ref.get_object() for ref in images.values()
                                  if ref.get_object().get("/Subtype") == "/Image"
                                  and int(ref.get_object().get("/Width",0)) >= 150
                                  and int(ref.get_object().get("/Height",0)) >= 100
                                  and int(ref.get_object().get("/Width",0))*b == int(ref.get_object().get("/Height",0))*a]
                        if not scenic:
                            problems.append(f"{pkg.slug}: no aspect-correct scenic raster embedded on page {index}")
                        else:
                            for image_object in scenic:
                                # Verify the actual PDF raster, not just the paths
                                # requested by the image-selection code.
                                key = hashlib.sha256(image_object.get_data()).hexdigest()
                                if key in embedded_photo_hashes:
                                    problems.append(f"{pkg.slug}: repeated embedded scenic image on page {index}")
                                embedded_photo_hashes.add(key)
                            width=max(int(x.get("/Width",0)) for x in scenic)
                            if width < 750:
                                lower_density.append((pkg.slug,index,width))
                    if not (1 <= n_pages <= 15):
                        problems.append(pkg.slug + ": " + str(n_pages) + " pages")
                except Exception as exc:
                    problems.append(pkg.slug + ": " + type(exc).__name__ + ": " + str(exc)[:160])
        print("CATALOGUE_PDF_AUDIT categories=", categories, "pages_without_photo=", pages_without_photo, "packages_checked=", seen,
              "insufficient_approved_photos=", len(empty_photo_pools),
              "render_errors=", len(problems), "depth_effect_covers=", depth_effect_covers,
              "refreshed_covers=", refreshed_covers, "retained_covers=", retained_covers,
              "packages_needing_more_distinct_photos=", len(incomplete_photo_pages),
              "total_missing_distinct_photos=", sum(deficit for _slug, deficit in incomplete_photo_pages))
        print('PHOTO_NATIVE_DENSITY below_120_dpi=', len(lower_density), 'covers=', sum(page==1 for _,page,_ in lower_density), 'minimum_width=', min((w for _,_,w in lower_density),default=750))
        if empty_photo_pools:
            print("CATALOGUE_PDF_NEEDS_PHOTOS", ",".join(empty_photo_pools[:140]))
        self.assertGreaterEqual(categories.get("group", 0), 27, "Group tours were not loaded")
        self.assertGreaterEqual(seen, 105, "Full imported tour catalogue was not loaded")
        self.assertEqual(reviewed_seen, set(reviewed), 'Reviewed catalogue differs from imported tours')
        self.assertFalse(problems, "PDF issues: " + "; ".join(problems[:20]))

class PremiumCoverLayoutTests(TestCase):
    def test_condensed_title_fits_short_and_long_names(self):
        from travel.pdf import _fonts
        from travel.premium_cover import register_cover_font, title_layout
        from reportlab.pdfbase import pdfmetrics
        _fonts()
        font=register_cover_font()
        for title in ("JAIPUR", "AYODHYA PRAYAGRAJ", "KULLU MANALI DALHOUSIE",
                      "ANDAMAN PORT BLAIR HAVELOCK NEIL ISLAND"):
            lines,size,scale=title_layout(title,396,font)
            self.assertEqual(" ".join(lines),title)
            self.assertLessEqual(len(lines),3)
            for line in lines:
                self.assertLessEqual(pdfmetrics.stringWidth(line,font,size)*scale,396.01)

    def test_scenic_fade_uses_real_photo_dimensions(self):
        from PIL import Image
        from travel.premium_cover import scenic_photo, skyline_mask
        sample=Image.new("RGB",(1200,700),(120,160,190))
        scenic=scenic_photo(sample)
        self.assertEqual(scenic.width*17,scenic.height*35)
        self.assertLessEqual(scenic.width,1200)
        self.assertLessEqual(scenic.height,700)
        self.assertIsNone(skyline_mask(sample))

    def test_native_cover_and_strip_never_stretch_or_upscale(self):
        from PIL import Image
        from travel.premium_cover import cover_photo, scenic_photo
        for size in ((960,720),(1600,320),(720,1280),(3000,2000)):
            image=Image.new("RGB",size,(40,110,170))
            cover=cover_photo(image)
            strip=scenic_photo(image)
            self.assertEqual(cover.width*3,cover.height*2)
            self.assertEqual(strip.width*17,strip.height*35)
            for photo in (cover,strip):
                self.assertLessEqual(photo.width,size[0])
                self.assertLessEqual(photo.height,size[1])


    def test_sunset_grade_warms_photo_without_changing_geometry(self):
        from PIL import Image
        from travel.premium_cover import sunset_grade
        source = Image.new("RGB", (640, 480), (120, 150, 190))
        result = sunset_grade(source)
        self.assertEqual(result.size, source.size)
        self.assertGreater(result.getpixel((0, 0))[0], 120)
        self.assertLess(result.getpixel((0, 0))[2], 190)
        self.assertEqual(source.getpixel((0, 0)), (120, 150, 190))

    def test_reference_row_icons_are_semantic_and_render_as_vectors(self):
        from reportlab.pdfgen import canvas
        from travel.compact_pdf import row_icon, draw_row_icon
        checks = [
            ("02 / DAY-WISE JOURNEY", "DAY 01", "Arrival", "suitcase"),
            ("02 / DAY-WISE JOURNEY", "DAY 02", "Visit Amber Fort", "landmark"),
            ("02 / DAY-WISE JOURNEY", "DAY 03", "Departure", "plane"),
            ("03 / STAY COLLECTION", "DELUXE", "Hotel", "bed"),
            ("04 / SIGHTSEEING", "SIGHTSEEING", "Museum", "camera"),
            ("05 / PACKAGE SCOPE", "PACKAGE SCOPE", "Not included", "minus"),
            ("05 / PACKAGE SCOPE", "MEAL PLAN", "Breakfast", "meal"),
            ("06 / PRICING", "ESTIMATED PRICE", "Total", "wallet"),
        ]
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        for i, (section, eyebrow, headline, expected) in enumerate(checks):
            self.assertEqual(row_icon(section, eyebrow, headline), expected)
            draw_row_icon(c, expected, 30, 30 + i * 30, 12)
        c.showPage()
        c.save()
        self.assertEqual(len(PdfReader(io.BytesIO(buf.getvalue())).pages), 1)


class ScenicSelectionTests(TestCase):
    def test_generic_city_panorama_does_not_displace_actual_landmark(self):
        from pathlib import Path
        from travel.pdf_photo_picker import scenic_tier, TourPhotoPicker
        subjects = [
            ("city", "View from Jaisalmer fort.jpg"),
            ("city2", "Jodhpur city view from Meherangarh Fort.jpg"),
            ("fort", "Jaisalmer Fort Panorama.jpg"),
            ("lake", "City Palace by lake Pichola, Udaipur.jpg"),
        ]
        picker = TourPhotoPicker.__new__(TourPhotoPicker)
        picker.candidates = [
            dict(path=Path(key), sig=key, kind="destination", label="Rajasthan",
                 title=title, scenic_tier=scenic_tier(title))
            for key, title in subjects
        ]
        picker.repeat_counts = {}
        picker.used = set()
        self.assertEqual(scenic_tier("File:Kochi_Skyline.jpg"), 0)
        self.assertEqual(scenic_tier("View of Jaipur city from Hawa Mahal.jpg"), 0)
        self.assertEqual(scenic_tier("Panorama of Nainital town and lake.jpg"), 2)
        self.assertEqual(scenic_tier("Diu Fort Sea View.JPG"), 2)
        for _ in range(2):
            self.assertIn(picker.select("Rajasthan"), (Path("fort"), Path("lake")))
        self.assertIsNone(picker.select("Rajasthan"))
        self.assertIn(picker.select("Rajasthan", allow_repeat=True), (Path("fort"), Path("lake")))


class UniqueCoverReservationTests(TestCase):
    def test_final_cover_reserves_visual_duplicates(self):
        from pathlib import Path
        from travel.pdf_photo_picker import TourPhotoPicker
        picker = TourPhotoPicker.__new__(TourPhotoPicker)
        picker.used = {"old"}
        picker.repeat_counts = {"old": 1}
        picker.candidates = [
            {"path": Path("encoded-cover"), "sig": "duplicate"},
            {"path": Path("other"), "sig": "other"},
        ]
        with patch.object(picker, "_fingerprint", return_value="cover"), \
             patch.object(picker, "_visual_signature", side_effect=lambda path: {
                 "cover": 0b10101010, "encoded-cover": 0b10101011,
                 "other": 0b1111111111111111,
             }[str(path)]):
            picker.reserve_cover(Path("cover"))
        self.assertEqual(picker.used, {"cover", "duplicate"})
        self.assertEqual(picker.repeat_counts, {"cover": 1, "duplicate": 1})
