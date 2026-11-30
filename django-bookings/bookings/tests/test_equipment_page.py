"""S2-07 page test: equipment filter on "All bookable rooms"."""

import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test the bookings pages.")

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.tests.helpers import make_user

EQUIPMENT = {"r1": {"projector"}, "r2": {"projector", "whiteboard"}}
CHOICES = [("Projector", "Projector"), ("Whiteboard", "Whiteboard")]


def fake_layer():
    rooms = [
        Obj(id="r1", name="A010", building="A", capacity=10, bookable=True),
        Obj(id="r2", name="A020", building="A", capacity=50, bookable=True),
        Obj(id="r3", name="B020", building="B", capacity=50, bookable=True),
    ]
    return Obj(list_rooms=Mock(return_value=rooms))


@override_settings(ROOT_URLCONF="bookings.tests.urls")
class EquipmentFilterPageTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        for target, value in [
            ("bookings.views.get_data_layer", fake_layer()),
            ("bookings.views.get_room_equipment", EQUIPMENT),
            ("bookings.forms.equipment_choices", CHOICES),
        ]:
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def shown(self, **params):
        response = self.client.get(reverse("bookings:index"), params)
        self.assertEqual(response.status_code, 200)
        return response, [room.id for room in response.context["rooms"]]

    def test_page_offers_the_equipment_choices(self):
        response, _ = self.shown()
        self.assertContains(response, "Whiteboard")

    def test_without_equipment_all_rooms_are_shown(self):
        _, ids = self.shown()
        self.assertEqual(ids, ["r1", "r2", "r3"])

    def test_one_equipment(self):
        _, ids = self.shown(equipment=["Projector"])
        self.assertEqual(ids, ["r1", "r2"])

    def test_two_equipment_need_both(self):
        _, ids = self.shown(equipment=["Projector", "Whiteboard"])
        self.assertEqual(ids, ["r2"])

    def test_equipment_with_capacity(self):
        _, ids = self.shown(equipment=["Projector"], min_capacity=20)
        self.assertEqual(ids, ["r2"])

    def test_unknown_equipment_is_rejected_by_the_form(self):
        response = self.client.get(reverse("bookings:index"), {"equipment": ["Hologram"]})
        self.assertIsNone(response.context["rooms"])
