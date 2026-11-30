"""Shared URL registration: bookings:index is routed only when the app is enabled."""

import importlib

from django.test import SimpleTestCase
from django.urls import NoReverseMatch, clear_url_caches, reverse

import config.urls


def reload_shared_urls():
    clear_url_caches()
    importlib.reload(config.urls)


class SharedUrlRegistrationTests(SimpleTestCase):
    def setUp(self):
        # Rebuild the shared URLconf from the restored settings after each test.
        self.addCleanup(reload_shared_urls)

    def test_index_resolves_when_bookings_is_installed(self):
        with self.modify_settings(INSTALLED_APPS={"append": "bookings"}):
            reload_shared_urls()
            self.assertEqual(reverse("bookings:index"), "/bookings/")

    def test_no_route_when_bookings_is_not_installed(self):
        with self.modify_settings(INSTALLED_APPS={"remove": "bookings"}):
            reload_shared_urls()
            with self.assertRaises(NoReverseMatch):
                reverse("bookings:index")
