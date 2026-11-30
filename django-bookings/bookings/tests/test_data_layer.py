"""Unit tests for the Django ORM bookings data layer (S1-04 / S2-01 / S2-02)."""

import unittest
import uuid
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest(
        "Run with --settings=bookings.tests.settings to test the bookings data layer."
    )

from django.core.management import call_command
from django.test import TestCase

from accounts.tests.helpers import make_user
from bookings.data import DataLayer, get_data_layer
from bookings.dependencies import get_data_layer as get_dependency_data_layer
from bookings.features.conflicts import find_conflicts
from bookings.features.search import find_free_rooms, search_rooms
from bookings.models import Booking
from rooms.models import BlockedTime, Building, Room

BERLIN = ZoneInfo("Europe/Berlin")


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 25, hour, minute, tzinfo=BERLIN)


class DataLayerTests(TestCase):
    def setUp(self):
        self.data = DataLayer()
        self.user1 = make_user(email="student1@example.com")
        self.user2 = make_user(email="student2@example.com")

        self.building_a = Building.objects.create(
            building_id="B001", code="A", name="Building A"
        )
        self.building_b = Building.objects.create(
            building_id="B002", code="B", name="Building B"
        )
        self.building_itc2 = Building.objects.create(
            building_id="B003", code="ITC2", name="ITC2"
        )

        self.room_b = Room.objects.create(
            room_id="R002",
            room_name="Beta Study Room",
            building=self.building_itc2,
            capacity=6,
            bookable=True,
        )
        self.room_a = Room.objects.create(
            room_id="R001",
            room_name="Alpha Study Room",
            building=self.building_a,
            capacity=4,
            bookable=True,
        )
        self.room_closed = Room.objects.create(
            room_id="R007",
            room_name="Server Room",
            building=self.building_b,
            capacity=2,
            bookable=False,
        )

    def test_dependency_seam_returns_shared_data_layer(self):
        self.assertIs(get_dependency_data_layer(), get_data_layer())

    def test_list_rooms_adapts_team4_fields_and_orders_by_name(self):
        rooms = self.data.list_rooms()
        self.assertEqual([r.id for r in rooms], ["R001", "R002", "R007"])
        self.assertEqual(rooms[0].name, "Alpha Study Room")
        self.assertEqual(rooms[0].room_id, "R001")
        self.assertEqual(rooms[0].room_name, "Alpha Study Room")
        self.assertEqual(rooms[0].building, "A")
        self.assertEqual(rooms[0].capacity, 4)
        self.assertTrue(rooms[0].bookable)
        self.assertEqual(rooms[1].building, "ITC2")

    def test_get_room_found_and_missing(self):
        room = self.data.get_room("R001")
        self.assertIsNotNone(room)
        self.assertEqual(room.name, "Alpha Study Room")
        self.assertEqual(room.building, "A")
        self.assertIsNone(self.data.get_room("UNKNOWN"))

    def test_list_and_get_users(self):
        users = self.data.list_users()
        self.assertEqual({u.pk for u in users}, {self.user1.pk, self.user2.pk})
        self.assertEqual(self.data.get_user(self.user1.pk), self.user1)
        self.assertIsNone(self.data.get_user(uuid.uuid4()))
        self.assertIsNone(self.data.get_user("not-a-uuid"))

    def test_list_blocked_times_returns_team4_blocks_and_filters_by_room(self):
        b2 = BlockedTime.objects.create(
            block_id="BT0002",
            room=self.room_b,
            start=_dt(14),
            end=_dt(16),
            reason=BlockedTime.Reason.EXAM,
        )
        b1 = BlockedTime.objects.create(
            block_id="BT0001",
            room=self.room_a,
            start=_dt(10),
            end=_dt(12),
            reason=BlockedTime.Reason.LECTURE,
        )

        all_blocks = self.data.list_blocked_times()
        self.assertEqual([b.block_id for b in all_blocks], [b1.block_id, b2.block_id])

        r001_blocks = self.data.list_blocked_times(room_id="R001")
        self.assertEqual([b.block_id for b in r001_blocks], [b1.block_id])
        self.assertEqual(r001_blocks[0].room_id, "R001")
        self.assertEqual(r001_blocks[0].start, _dt(10))
        self.assertEqual(r001_blocks[0].end, _dt(12))

    def test_save_get_and_list_bookings_with_filters(self):
        b1 = Booking(
            room=self.room_a,
            user=self.user1,
            start=_dt(10),
            end=_dt(11),
            title="Algorithms prep",
        )
        b2 = Booking(
            room=self.room_b,
            user=self.user1,
            start=_dt(12),
            end=_dt(13),
            title="Group sync",
        )
        b3 = Booking(
            room=self.room_a,
            user=self.user2,
            start=_dt(14),
            end=_dt(15),
            title="Logic review",
        )
        self.data.save_booking(b1)
        self.data.save_booking(b2)
        self.data.save_booking(b3)

        self.assertEqual(self.data.get_booking(b1.id), b1)
        self.assertIsNone(self.data.get_booking(uuid.uuid4()))
        self.assertIsNone(self.data.get_booking("invalid-uuid"))

        all_bookings = self.data.list_bookings()
        self.assertEqual([b.id for b in all_bookings], [b1.id, b2.id, b3.id])

        room_a_bookings = self.data.list_bookings(room_id="R001")
        self.assertEqual([b.id for b in room_a_bookings], [b1.id, b3.id])

        user1_bookings = self.data.list_bookings(user_id=self.user1.pk)
        self.assertEqual([b.id for b in user1_bookings], [b1.id, b2.id])

        both_filters = self.data.list_bookings(room_id="R001", user_id=self.user1.pk)
        self.assertEqual([b.id for b in both_filters], [b1.id])

    def test_save_booking_persists_cancellation_without_deleting(self):
        booking = self.data.save_booking(
            Booking(room=self.room_a, user=self.user1, start=_dt(9), end=_dt(10))
        )
        booking.cancel()
        self.data.save_booking(booking)

        reloaded = self.data.get_booking(booking.id)
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.status, Booking.Status.CANCELLED)
        self.assertIsNotNone(reloaded.cancelled_at)

    def test_search_and_free_rooms_hide_blocked_rooms(self):
        matches = search_rooms(self.data, q="Alpha")
        self.assertEqual([r.id for r in matches], ["R001"])

        BlockedTime.objects.create(
            block_id="BT0001",
            room=self.room_a,
            start=_dt(10),
            end=_dt(12),
            reason=BlockedTime.Reason.MAINTENANCE,
        )

        free_during_block = find_free_rooms(
            self.data,
            _dt(10),
            _dt(11) + timedelta(minutes=30),
            conflict_checker=find_conflicts,
        )
        self.assertEqual([r.id for r in free_during_block], ["R002"])

        free_after_block = find_free_rooms(
            self.data,
            _dt(12),
            _dt(13),
            conflict_checker=find_conflicts,
        )
        self.assertEqual([r.id for r in free_after_block], ["R001", "R002"])

    def test_load_rooms_command_delegates_to_team4_load_room_data(self):
        out = StringIO()
        fixture = Path("/tmp/team4-json/rooms.json")
        with patch("bookings.management.commands.load_rooms.call_command") as mock_call:
            call_command("load_rooms", path=fixture, stdout=out)

        self.assertIn("deprecated", out.getvalue().lower())
        mock_call.assert_called_once()
        args, kwargs = mock_call.call_args
        self.assertEqual(args, ("load_room_data",))
        self.assertEqual(kwargs["dir"], str(fixture.parent))
