"""Page test for the capacity/building filters on "All bookable rooms"."""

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
        Obj(id="r1", name="A010", building="A", capacity=10, bookable=True),
        Obj(id="r2", name="A020", building="A", capacity=50, bookable=True),
        Obj(id="r3", name="B020", building="B", capacity=50, bookable=True),
        Obj(id="r4", name="A099", building="A", capacity=200, bookable=False),
    ]
    return Obj(list_rooms=Mock(return_value=rooms))


@override_settings(ROOT_URLCONF="bookings.tests.urls")
class RoomFilterPageTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        patcher = patch("bookings.views.get_data_layer", return_value=fake_layer())
        patcher.start()
        self.addCleanup(patcher.stop)

    def shown(self, **params):
        response = self.client.get(reverse("bookings:index"), params)
        self.assertEqual(response.status_code, 200)
        return response, [room.id for room in response.context["rooms"]]

    def test_no_filters_shows_all_bookable_rooms(self):
        response, ids = self.shown()
        self.assertEqual(ids, ["r1", "r2", "r3"])
        self.assertContains(response, "3 rooms found")

    def test_capacity_filter_hides_small_rooms(self):
        response, ids = self.shown(min_capacity=20)
        self.assertEqual(ids, ["r2", "r3"])
        self.assertContains(response, "A020")
        self.assertNotContains(response, "A010")

    def test_building_filter_shows_only_that_building(self):
        response, ids = self.shown(building="B")
        self.assertEqual(ids, ["r3"])
        self.assertContains(response, "B020")
        self.assertNotContains(response, "A020")

    def test_building_filter_ignores_case_and_spaces(self):
        _, ids = self.shown(building="  a ")
        self.assertEqual(ids, ["r1", "r2"])

    def test_capacity_and_building_combined(self):
        _, ids = self.shown(min_capacity=20, building="A")
        self.assertEqual(ids, ["r2"])

    def test_not_bookable_rooms_stay_hidden_even_if_they_match(self):
        _, ids = self.shown(min_capacity=100, building="A")
        self.assertEqual(ids, [])

    def test_no_match_shows_empty_message(self):
        response, ids = self.shown(min_capacity=500)
        self.assertEqual(ids, [])
        self.assertContains(response, "No rooms match your search")
