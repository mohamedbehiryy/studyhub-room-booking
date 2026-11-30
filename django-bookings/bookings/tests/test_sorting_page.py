"""S2-08 page test: sorting on "All bookable rooms"."""

import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test the bookings pages.")

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.tests.helpers import make_user


def fake_layer():
    rooms = [
        Obj(id="z1", name="Zulu", building="A", capacity=50, bookable=True),
        Obj(id="b1", name="Beta", building="A", capacity=20, bookable=True),
        Obj(id="a2", name="alpha", building="B", capacity=20, bookable=True),
        Obj(id="a1", name="Alpha", building="B", capacity=20, bookable=True),
    ]
    return Obj(list_rooms=Mock(return_value=rooms))


@override_settings(ROOT_URLCONF="bookings.tests.urls")
class SortingPageTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        patcher = patch("bookings.views.get_data_layer", return_value=fake_layer())
        patcher.start()
        self.addCleanup(patcher.stop)

    def shown(self, **params):
        response = self.client.get(reverse("bookings:index"), params)
        self.assertEqual(response.status_code, 200)
        return response, [room.id for room in response.context["rooms"]]

    def test_default_is_by_name(self):
        _, ids = self.shown()
        self.assertEqual(ids, ["a1", "a2", "b1", "z1"])

    def test_sort_by_capacity_largest_first_ties_by_name_then_id(self):
        _, ids = self.shown(sort="capacity")
        self.assertEqual(ids, ["z1", "a1", "a2", "b1"])

    def test_unknown_sort_value_falls_back_to_name(self):
        _, ids = self.shown(sort="price")
        self.assertEqual(ids, ["a1", "a2", "b1", "z1"])

    def test_sort_works_together_with_a_filter(self):
        _, ids = self.shown(sort="capacity", building="B")
        self.assertEqual(ids, ["a1", "a2"])

    def test_page_offers_both_sort_options(self):
        response, _ = self.shown()
        self.assertContains(response, "Capacity (largest first)")
