from django.test import SimpleTestCase, override_settings
from .curated_photos import photo_url
from .models import Destination, Package
from .website_cover import DESTINATION_COVERS, website_cover_credits

@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class WebsiteCoverTests(SimpleTestCase):
    def test_reviewed_legacy_destination_images_and_owner_overrides(self):
        for name, filename in DESTINATION_COVERS.items():
            with self.subTest(destination=name):
                package = Package(title=name + " Corporate Getaway", slug="demo", destination=Destination(name=name), base_price=1, cover_url=photo_url(name))
                self.assertTrue(package.cover.endswith("/" + filename), package.cover)
                package.cover_url = "https://example.com/owner.jpg"
                self.assertEqual(package.cover, package.cover_url)
                package.cover_image = "packages/owner.jpg"
                self.assertTrue(package.cover.endswith("/packages/owner.jpg"))

    def test_route_cover_is_not_used_after_route_changes(self):
        p = Package(title="Andaman Port Blair Havelock Beach Neil Island", slug="group-andaman-port-blair-havelock-beach-neil-island", destination=Destination(name="Andaman"), base_price=1)
        self.assertTrue(p.cover.endswith("/scenic-7c42896f5abccc83509f.jpg"))
        p.title = "Kashmir"
        p.destination = Destination(name="Kashmir")
        self.assertFalse(p.cover.endswith("/scenic-7c42896f5abccc83509f.jpg"))

    def test_reviewed_cover_credits(self):
        credited = dict(website_cover_credits())
        self.assertTrue(set(DESTINATION_COVERS.values()) <= set(credited))
        for filename in DESTINATION_COVERS.values():
            self.assertTrue(credited[filename]["source"])
            self.assertTrue(credited[filename]["author"])
