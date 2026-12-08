"""Regression tests for the owner-facing itinerary PDF and hotel manager."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from travel.models import Destination, Hotel, Package
from travel.admin import PackagePdfAdminForm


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
