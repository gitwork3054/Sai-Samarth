from django.test import SimpleTestCase, override_settings
from .curated_photos import photo_url
from .models import Destination, Package
from django.conf import settings
from .website_cover import DESTINATION_COVERS, website_cover_credits, _reviewed_routes, _verified_file, _index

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
        self.assertTrue(p.cover.endswith("/scenic-d2ca68026e57502d2ca4.jpg"))
        p.title = "Kashmir"
        p.destination = Destination(name="Kashmir")
        self.assertFalse(p.cover.endswith("/scenic-d2ca68026e57502d2ca4.jpg"))

    def test_reviewed_cover_credits(self):
        credited = dict(website_cover_credits())
        self.assertTrue(set(DESTINATION_COVERS.values()) <= set(credited))
        for filename in DESTINATION_COVERS.values():
            self.assertTrue(credited[filename]["source"])
            self.assertTrue(credited[filename]["author"])

    def test_catalogue_has_unique_checksum_verified_covers(self):
        base = str(settings.BASE_DIR)
        routes = _reviewed_routes(base)
        self.assertEqual(len(routes), 105)
        hashes = set()
        for slug, row in routes.items():
            with self.subTest(slug=slug):
                filename = row["file"]
                self.assertTrue(_verified_file(base, filename))
                digest = _index(base)[filename]["sha256"]
                self.assertNotIn(digest, hashes)
                hashes.add(digest)

    def test_andaman_homepage_packages_use_distinct_covers(self):
        routes = _reviewed_routes(str(settings.BASE_DIR))
        covers = set()
        for slug, row in routes.items():
            if "andaman" not in slug and "port-blair-havelock" not in slug:
                continue
            package = Package(title=slug.replace("-", " "), slug=slug,
                              destination=Destination(name="Andaman & Nicobar"),
                              source_details={"route": [{"city": row["city"]}]}, base_price=1)
            self.assertTrue(package.cover.endswith("/" + row["file"]), package.cover)
            covers.add(package.cover)
        self.assertEqual(len(covers), 7)
