from unittest.mock import patch
"""Regression tests for the owner-facing itinerary PDF and hotel manager."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from travel.models import Destination, Hotel, Package
from travel.admin import PackagePdfAdminForm


@override_settings(SECURE_SSL_REDIRECT=False)
class PackagePdfManagerTests(TestCase):
    def setUp(self):
        self.destination = Destination.objects.create(
            name="PDF manager test destination", region="domestic",
            state_or_country="Gujarat"
        )
        self.package = Package.objects.create(
            title="PDF Manager Sample", destination=self.destination,
            base_price=25000, short_description="Sample package",
            slug="pdf-manager-sample", is_active=True,
        )

    def test_uploaded_pdf_is_used_for_public_download(self):
        payload = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
        self.package.custom_itinerary_pdf = SimpleUploadedFile(
            "owner-itinerary.pdf", payload, content_type="application/pdf"
        )
        self.package.use_custom_pdf = True
        self.package.save()
        response = self.client.get(reverse("package_pdf", args=[self.package.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), payload)

    def test_public_preview_displays_uploaded_pdf_inline(self):
        self.package.custom_itinerary_pdf = SimpleUploadedFile(
            "owner-itinerary.pdf", b"%PDF-1.4\n%%EOF",
            content_type="application/pdf"
        )
        self.package.use_custom_pdf = True
        self.package.save()
        response = self.client.get(reverse("package_pdf", args=[self.package.slug]) + "?preview=1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("inline", response["Content-Disposition"])

    def test_unpublished_package_is_hidden_from_public(self):
        self.package.is_active = False
        self.package.save()
        response = self.client.get(reverse("package_pdf", args=[self.package.slug]))
        self.assertEqual(response.status_code, 404)

    def test_hotel_pdf_visibility_defaults_to_true(self):
        hotel = Hotel.objects.create(
            package=self.package, name="Sample Hotel", tier="standard"
        )
        self.assertTrue(hotel.include_in_pdf)
        hotel.include_in_pdf = False
        hotel.save()
        self.assertFalse(Hotel.objects.get(pk=hotel.pk).include_in_pdf)

    def test_invalid_pdf_upload_rejected(self):
        form = PackagePdfAdminForm(instance=self.package, data={
            "title": self.package.title,
            "slug": self.package.slug,
            "destination": self.destination.pk,
            "tour_type": "individual",
            "days": 5,
            "nights": 4,
            "short_description": "Sample package",
            "base_price": 25000,
            "child_price": 0,
            "infant_price": 0,
            "deluxe_upgrade": 0,
            "premium_upgrade": 0,
            "discount_percent": 0,
            "display_order": 100,
        }, files={
            "custom_itinerary_pdf": SimpleUploadedFile(
                "fake.pdf", b"NOT A PDF", content_type="application/pdf"
            )
        })
        self.assertFalse(form.is_valid())
        self.assertIn("custom_itinerary_pdf", form.errors)


    def test_customized_pdf_uses_customer_choices_and_server_price(self):
        from travel.models import OptionalActivity, DepartureCity
        DepartureCity.objects.create(package=self.package, city="Vadodara", surcharge=500)
        experience = OptionalActivity.objects.create(
            package=self.package, name="Sunset cruise", adult_price=1200, child_price=600
        )
        self.package.deluxe_upgrade = 2500
        self.package.save()
        with patch("travel.cinematic_pdf.build_cinematic_pdf", return_value=b"%PDF-1.4\n%%EOF") as builder:
            response = self.client.post(
                reverse("customized_package_pdf", args=[self.package.slug]),
                {"adults": "2", "children": "1", "hotel_tier": "deluxe",
                 "departure_city": "Vadodara", "activities": str(experience.pk)},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("customized.pdf", response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "private, no-store")
        choice = builder.call_args.kwargs["customization"]
        self.assertEqual(choice["tier"], "deluxe")
        self.assertEqual(choice["quote"]["activities"], ["Sunset cruise"])
        self.assertEqual(choice["quote"]["departure_surcharge"], 1500)
        self.assertEqual(choice["quote"]["hotel_upgrade"], 7500)
        self.assertEqual(choice["quote"]["total"], 3*25000 + 7500 + 1500 + 2*1200 + 600)

    def test_customized_pdf_rejects_tampered_inputs(self):
        url = reverse("customized_package_pdf", args=[self.package.slug])
        for invalid in (
            {"adults": "100", "hotel_tier": "standard"},
            {"adults": "2", "hotel_tier": "luxury"},
            {"adults": "2", "hotel_tier": "deluxe", "activities": "99999999"},
            {"adults": "2", "hotel_tier": "deluxe", "departure_city": "Not offered"},
        ):
            self.assertEqual(self.client.post(url, invalid).status_code, 400)

    def test_customized_pdf_is_not_available_for_inactive_package(self):
        self.package.is_active = False
        self.package.save()
        self.assertEqual(
            self.client.post(reverse("customized_package_pdf", args=[self.package.slug]),
                             {"adults": "2", "hotel_tier": "standard"}).status_code, 404
        )


    def test_default_pdf_regenerates_latest_admin_data(self):
        from travel.models import ItineraryDay
        itinerary = ItineraryDay.objects.create(
            package=self.package, day_number=1,
            title="Arrival", description="Initial itinerary"
        )
        self.assertFalse(self.package.use_custom_pdf)
        with patch("travel.views.build_itinerary_pdf", return_value=b"%PDF-1.4\ninitial") as pdf:
            response = self.client.get(reverse("package_pdf", args=[self.package.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(pdf.called)
        itinerary.description = "Updated by admin"
        itinerary.save()
        self.package.base_price = 29000
        self.package.save()
        with patch("travel.views.build_itinerary_pdf", return_value=b"%PDF-1.4\nupdated") as pdf:
            self.client.get(reverse("package_pdf", args=[self.package.slug]))
        self.assertTrue(pdf.called)
        latest = pdf.call_args.args[0]
        self.assertEqual(latest.base_price, 29000)
        self.assertEqual(latest.itinerary.get().description, "Updated by admin")


    def test_standard_pdf_never_exceeds_fifteen_pages(self):
        """Regression: lengthy itineraries must be grouped, not extended to 40 pages."""
        import re
        from travel.models import ItineraryDay, SiteSettings
        from travel.cinematic_pdf import build_cinematic_pdf
        for number in range(1, 36):
            ItineraryDay.objects.create(
                package=self.package, day_number=number,
                title="Tour day " + str(number),
                description=("See the destination's actual highlights. " * 15),
                meals="Breakfast", stay="Local hotel"
            )
        blob = build_cinematic_pdf(self.package, SiteSettings.get())
        pages = len(re.findall(rb"/Type\s*/Page\b", blob))
        self.assertGreater(pages, 1)
        self.assertLessEqual(pages, 15)

    def test_customized_pdf_never_exceeds_fifteen_pages(self):
        import re
        from travel.models import ItineraryDay, SiteSettings
        from travel.cinematic_pdf import build_cinematic_pdf
        from travel.services import calculate_price
        for number in range(1, 23):
            ItineraryDay.objects.create(
                package=self.package, day_number=number,
                title="Journey day " + str(number), description="Full schedule and local visits."
            )
        quote = calculate_price(self.package, 2, 0, "deluxe")
        blob = build_cinematic_pdf(
            self.package, SiteSettings.get(),
            customization={"adults": 2, "children": 0, "tier": "deluxe",
                           "tier_label": "Deluxe", "departure_city": "", "quote": quote}
        )
        self.assertLessEqual(len(re.findall(rb"/Type\s*/Page\b", blob)), 15)


    def test_pdf_photos_rotate_without_repeating_or_using_other_packages(self):
        import io
        import tempfile
        from PIL import Image
        from django.test import override_settings
        from travel.models import PackageImage
        from travel.pdf_photo_picker import TourPhotoPicker

        def image_bytes(rgb):
            out = io.BytesIO()
            Image.new("RGB", (1100, 680), rgb).save(out, "PNG")
            return out.getvalue()

        with tempfile.TemporaryDirectory() as media_dir:
            with override_settings(MEDIA_ROOT=media_dir):
                for name, color in (("Mehrangarh Fort", (90, 35, 60)),
                                    ("Jaswant Thada", (85, 110, 130))):
                    PackageImage.objects.create(
                        package=self.package, caption=name,
                        image=SimpleUploadedFile(name.replace(" ", "_")+".png",
                                                 image_bytes(color), content_type="image/png")
                    )
                unreviewed = TourPhotoPicker(self.package, [])
                self.assertIsNone(unreviewed.select("Mehrangarh Fort"))
                approved = [(item.image.path, item.caption)
                            for item in self.package.gallery.all()]
                picker = TourPhotoPicker(self.package, approved)
                first = picker.select("Sightseeing Mehrangarh Fort", kind="sightseeing")
                second = picker.select("Visit Jaswant Thada", kind="sightseeing")
                self.assertIsNotNone(first)
                self.assertIsNotNone(second)
                self.assertNotEqual(str(first), str(second))
                self.assertIsNone(picker.select("Another brochure page"))

    def test_picker_rejects_people_photos_by_caption_and_deduplicates_scenery(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from travel.pdf_photo_picker import TourPhotoPicker

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            landscape = folder / "mehrangarh_fort.jpg"
            portrait = folder / "tourist_portrait.jpg"
            Image.new("RGB", (1100, 700), (72, 112, 190)).save(landscape)
            Image.new("RGB", (1100, 700), (112, 132, 160)).save(portrait)
            picker = TourPhotoPicker.__new__(TourPhotoPicker)
            picker.candidates = []
            picker.seen = set()
            picker.seen_visual = []
            picker.used = set()
            picker.add(landscape, "Mehrangarh Fort", "sightseeing")
            picker.add(portrait, "Tourist portrait", "destination")
            picker.add(landscape, "Mehrangarh Fort", "destination")
            self.assertEqual(len(picker.candidates), 1)
            self.assertIsNotNone(picker.select("Mehrangarh Fort"))
            self.assertIsNone(picker.select("Another page"))

    def test_real_generated_pdf_download_returns_valid_pdf(self):
        """Exercise the actual public endpoint, not a mocked PDF builder."""
        import re
        with patch("travel.pdf_photo_picker.TourPhotoPicker._add_commons_location_photos"):
            response = self.client.get(reverse("package_pdf", args=[self.package.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertLessEqual(len(re.findall(rb"/Type\\s*/Page\\b", response.content)), 15)

    def test_reviewed_pdf_photo_approval_and_route_matching(self):
        """No unapproved or wrong-destination photo can enter a brochure."""
        import io
        import tempfile
        from PIL import Image
        from travel.models import PackagePdfPhoto
        from travel.pdf_photo_picker import TourPhotoPicker

        self.destination.name = "Jaipur"
        self.destination.save()
        self.package.title = "Jaipur Hawa Mahal Getaway"
        self.package.save()

        def upload(name, color):
            out = io.BytesIO()
            Image.new("RGB", (1000, 800), color).save(out, "JPEG")
            return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")

        with tempfile.TemporaryDirectory() as folder:
            with override_settings(MEDIA_ROOT=folder):
                PackagePdfPhoto.objects.create(
                    package=self.package, image=upload("jaipur-view.jpg", (110, 140, 175)),
                    depicted_place="Jaipur", photo_credit="Original photo, verified",
                    approved=True
                )
                PackagePdfPhoto.objects.create(
                    package=self.package, image=upload("unreviewed.jpg", (155, 115, 115)),
                    depicted_place="Jaipur", photo_credit="Not reviewed", approved=False
                )
                PackagePdfPhoto.objects.create(
                    package=self.package, image=upload("kerala.jpg", (40, 150, 95)),
                    depicted_place="Kerala", photo_credit="Wrong route", approved=True
                )
                picker = TourPhotoPicker(self.package, [])
                self.assertEqual(len(picker.candidates), 1)
                self.assertIn("jaipur", picker.select("Jaipur").stem)
                self.assertIsNone(picker.select("Next page"))

    def test_manual_pdf_cover_requires_visual_approval(self):
        """Manual PDF covers do not bypass the no-people and exact-place review."""
        import io
        import tempfile
        from PIL import Image
        from travel.cinematic_pdf import matched_photo

        out = io.BytesIO()
        Image.new("RGB", (1100, 900), (120, 155, 175)).save(out, "JPEG")
        with tempfile.TemporaryDirectory() as folder:
            with override_settings(MEDIA_ROOT=folder):
                self.package.pdf_cover_image = SimpleUploadedFile(
                    "cover.jpg", out.getvalue(), content_type="image/jpeg"
                )
                self.package.pdf_cover_verified = False
                self.package.save()
                cover, _ = matched_photo(self.package)
                self.assertIsNone(cover)
                self.package.pdf_cover_verified = True
                self.package.save()
                cover, _ = matched_photo(self.package)
                self.assertIsNotNone(cover)

    def test_every_page_has_a_different_photo_when_nine_are_approved(self):
        """A fully curated 9-page tour uses nine different route photos."""
        import io
        import tempfile
        from PIL import Image
        from travel.models import PackagePdfPhoto, SiteSettings
        from travel.compact_pdf import CompactBrochure
        from travel.pdf_photo_picker import TourPhotoPicker

        self.destination.name = "Jaipur"
        self.destination.save()
        self.package.title = "Jaipur Scenic Holiday"
        self.package.save()

        with tempfile.TemporaryDirectory() as folder:
            with override_settings(MEDIA_ROOT=folder):
                for i in range(9):
                    out = io.BytesIO()
                    Image.new("RGB", (1050, 750), (50 + i * 13, 30 + i * 17, 90)).save(out, "JPEG")
                    PackagePdfPhoto.objects.create(
                        package=self.package,
                        image=SimpleUploadedFile("scenic_%02d.jpg" % i, out.getvalue(), content_type="image/jpeg"),
                        depicted_place="Jaipur",
                        photo_credit="Reviewed and permitted",
                        approved=True,
                        order=i,
                    )
                picked = TourPhotoPicker(self.package, [])
                self.assertEqual(len(picked.candidates), 9)
                observed = []
                original = CompactBrochure.scenic_footer

                def capture(brochure):
                    observed.append(str(brochure._page_photo))
                    return original(brochure)

                with patch.object(CompactBrochure, "scenic_footer", capture):
                    brochure = CompactBrochure(self.package, SiteSettings.get())
                    result = brochure.render()
                used = [str(brochure.photo)] + observed
                self.assertTrue(result.startswith(b"%PDF"))
                self.assertEqual(len(used), 9)
                self.assertEqual(len(set(used)), 9)
                self.assertNotIn("None", used)
