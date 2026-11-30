"""S2-06: Bookings privacy adapter (export and account deletion)."""

import json
import unittest
from datetime import timedelta

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test the bookings privacy adapter.")

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.tests.helpers import TEST_PASSWORD, make_user
from bookings.models import Booking
from bookings.privacy import BookingsPrivacyAdapter
from rooms.models import Building, Room
from privacy.adapters import PrivacyAdapter
from privacy.services import deletion_blockers, export_user_data, get_adapters

ADAPTER_PATH = "bookings.privacy.BookingsPrivacyAdapter"
ALL_ADAPTERS = [
    ADAPTER_PATH,
    "privacy.tests.adapters.GroupsAdapter",
    "privacy.tests.adapters.CalendarAdapter",
    "privacy.tests.adapters.RoomsAdapter",
]


def tomorrow_at(hour):
    day = timezone.localtime() + timedelta(days=1)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0)


class BookingsPrivacyAdapterTests(TestCase):
    def setUp(self):
        self.building = Building.objects.create(
            building_id="B001",
            code="A",
            name="Building A",
        )
        self.room = Room.objects.create(
            room_id="R001",
            room_name="A012",
            building=self.building,
            capacity=120,
            bookable=True,
        )
        self.user = make_user()
        self.other = make_user(email="other-student@example.com", first_name="Other")

        self.active_booking = Booking.objects.create(
            room=self.room,
            user=self.user,
            start=tomorrow_at(10),
            end=tomorrow_at(12),
            title="Study Session",
        )
        self.cancelled_booking = Booking.objects.create(
            room=self.room,
            user=self.user,
            start=tomorrow_at(14),
            end=tomorrow_at(15),
            title="Cancelled Session",
        )
        self.cancelled_booking.cancel()

        self.other_booking = Booking.objects.create(
            room=self.room,
            user=self.other,
            start=tomorrow_at(16),
            end=tomorrow_at(18),
            title="Other User Booking",
        )
        self.adapter = BookingsPrivacyAdapter()

    def test_adapter_implements_contract_and_is_registered_by_dotted_path(self):
        self.assertIsInstance(self.adapter, PrivacyAdapter)
        self.assertEqual(self.adapter.key, "bookings")
        self.assertEqual(self.adapter.label, "Room Booking")
        self.assertEqual(self.adapter.app_labels, ("bookings",))
        with override_settings(PRIVACY_ADAPTERS=[ADAPTER_PATH]):
            self.assertEqual([type(adapter) for adapter in get_adapters()], [BookingsPrivacyAdapter])

    def test_export_contains_only_users_own_bookings_and_is_json_serializable(self):
        data = self.adapter.export_data(self.user)
        serialized = json.dumps(data)

        self.assertEqual(len(data["bookings"]), 2)
        first, second = data["bookings"]
        self.assertEqual(first["id"], str(self.active_booking.id))
        self.assertEqual(first["room_id"], "R001")
        self.assertEqual(first["status"], Booking.Status.ACTIVE)
        self.assertEqual(first["title"], "Study Session")
        self.assertIsNone(first["cancelled_at"])

        self.assertEqual(second["id"], str(self.cancelled_booking.id))
        self.assertEqual(second["status"], Booking.Status.CANCELLED)
        self.assertIsNotNone(second["cancelled_at"])

        self.assertNotIn(str(self.other_booking.id), serialized)
        self.assertNotIn("Other User Booking", serialized)
        self.assertNotIn("other-student@example.com", serialized)

    @override_settings(PRIVACY_ADAPTERS=ALL_ADAPTERS)
    def test_team5_export_includes_bookings_module(self):
        data = export_user_data(self.user)
        self.assertTrue(data["complete_for_required_modules"])
        self.assertIn("bookings", data["modules"])
        self.assertNotIn("bookings", data["missing_modules"])
        self.assertEqual(len(data["modules"]["bookings"]["bookings"]), 2)

    def test_our_relations_do_not_block_deletion(self):
        with override_settings(PRIVACY_ADAPTERS=ALL_ADAPTERS):
            self.assertEqual(deletion_blockers(self.user), [])

    def test_delete_data_removes_only_users_bookings(self):
        self.adapter.validate_delete(self.user)
        self.adapter.delete_data(self.user)

        self.assertFalse(Booking.objects.filter(user=self.user).exists())
        self.assertTrue(Booking.objects.filter(pk=self.other_booking.pk).exists())

    @override_settings(PRIVACY_ADAPTERS=ALL_ADAPTERS)
    def test_full_account_deletion_through_privacy_centre_succeeds(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("privacy:delete"),
            {
                "password": TEST_PASSWORD,
                "confirmation": "DELETE",
                "acknowledge": "on",
            },
        )
        self.assertEqual(response.url, reverse("accounts:login"))
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Booking.objects.filter(pk=self.active_booking.pk).exists())
        self.assertFalse(Booking.objects.filter(pk=self.cancelled_booking.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.other.pk).exists())
        self.assertTrue(Booking.objects.filter(pk=self.other_booking.pk).exists())
