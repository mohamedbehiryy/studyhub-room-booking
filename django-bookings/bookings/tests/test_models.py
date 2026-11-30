"""S1-02 / S2-02: the Booking model pointing to Team 4's rooms.Room."""

import unittest
import uuid
from datetime import timedelta

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test the bookings models.")

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.tests.helpers import make_user
from bookings import models as bookings_models
from bookings.models import Booking
from rooms.models import Building, Room


def tomorrow_at(hour):
    day = timezone.localtime() + timedelta(days=1)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0)


class BookingModelTests(TestCase):
    def setUp(self):
        self.building = Building.objects.create(building_id="B001", code="A", name="Building A")
        self.room = Room.objects.create(
            room_id="R001", room_name="A012", building=self.building, capacity=120, bookable=True
        )
        self.user = make_user()

    def book(self, **kwargs):
        kwargs.setdefault("room", self.room)
        kwargs.setdefault("user", self.user)
        kwargs.setdefault("start", tomorrow_at(10))
        kwargs.setdefault("end", tomorrow_at(12))
        return Booking.objects.create(**kwargs)

    def test_new_booking_has_uuid_and_defaults(self):
        booking = self.book()
        booking.refresh_from_db()
        self.assertIsInstance(booking.pk, uuid.UUID)
        self.assertEqual(booking.status, Booking.Status.ACTIVE)
        self.assertEqual(booking.title, "")
        self.assertIsNotNone(booking.created_at)
        self.assertIsNone(booking.cancelled_at)

    def test_ids_are_unique(self):
        first = self.book()
        second = self.book(start=tomorrow_at(12), end=tomorrow_at(14))
        self.assertNotEqual(first.pk, second.pk)

    def test_times_are_stored_timezone_aware(self):
        booking = self.book()
        booking.refresh_from_db()
        self.assertTrue(timezone.is_aware(booking.start))
        self.assertTrue(timezone.is_aware(booking.end))
        self.assertEqual(booking.start, tomorrow_at(10))

    def test_database_rejects_end_not_after_start(self):
        for end in (tomorrow_at(10), tomorrow_at(9)):
            with self.subTest(end=end), self.assertRaises(IntegrityError), transaction.atomic():
                self.book(end=end)
        self.assertEqual(Booking.objects.count(), 0)

    def test_full_clean_rejects_end_not_after_start(self):
        booking = Booking(room=self.room, user=self.user, start=tomorrow_at(10), end=tomorrow_at(10))
        with self.assertRaises(ValidationError) as caught:
            booking.full_clean()
        self.assertIn("end", caught.exception.message_dict)

    def test_unknown_status_is_rejected(self):
        booking = Booking(room=self.room, user=self.user, start=tomorrow_at(10), end=tomorrow_at(12), status="done")
        with self.assertRaises(ValidationError):
            booking.full_clean()

    def test_created_at_is_set_once_and_updated_at_changes_on_save(self):
        booking = self.book()
        created, updated = booking.created_at, booking.updated_at
        booking.title = "Exam prep"
        booking.save()
        booking.refresh_from_db()
        self.assertEqual(booking.created_at, created)
        self.assertGreater(booking.updated_at, updated)

    def test_cancel_keeps_the_record(self):
        booking = self.book()
        created, updated = booking.created_at, booking.updated_at
        booking.cancel()
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertIsNotNone(booking.cancelled_at)
        self.assertEqual(booking.created_at, created)
        self.assertGreater(booking.updated_at, updated)
        self.assertTrue(Booking.objects.filter(pk=booking.pk).exists())

    def test_cancel_twice_keeps_the_first_cancel_time(self):
        booking = self.book()
        booking.cancel()
        first = Booking.objects.get(pk=booking.pk).cancelled_at
        booking.cancel()
        self.assertEqual(Booking.objects.get(pk=booking.pk).cancelled_at, first)

    def test_setting_status_cancelled_sets_cancelled_at(self):
        booking = self.book()
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status"])
        booking.refresh_from_db()
        self.assertIsNotNone(booking.cancelled_at)

    def test_cancelled_at_only_with_cancelled_status(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.book(cancelled_at=timezone.now())

    def test_room_with_bookings_cannot_be_deleted(self):
        booking = self.book()
        with self.assertRaises(ProtectedError):
            self.room.delete()
        booking.cancel()
        with self.assertRaises(ProtectedError):
            self.room.delete()

    def test_user_with_bookings_cannot_be_deleted_directly(self):
        self.book()
        with self.assertRaises(ProtectedError):
            self.user.delete()

    def test_booking_points_to_team4_room_and_standin_model_is_removed(self):
        self.assertFalse(hasattr(bookings_models, "Room"))
        self.assertIs(Booking._meta.get_field("room").related_model, Room)
        booking = self.book()
        self.assertEqual(booking.room_id, "R001")
        self.assertEqual(self.room.bookings.get().pk, booking.pk)


class BookingRoomMigrationTests(TransactionTestCase):
    """S2-02: migration repoints Booking.room to rooms.Room while keeping existing bookings."""

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("bookings", "0002_point_booking_room_to_rooms_room")])
        super().tearDown()

    def test_migration_preserves_existing_bookings_and_removes_standin_room(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("bookings", "0001_initial"), ("rooms", "0001_initial")])
        executor.loader.build_graph()
        old_apps = executor.loader.project_state(
            [("bookings", "0001_initial"), ("rooms", "0001_initial")]
        ).apps

        StandInRoom = old_apps.get_model("bookings", "Room")
        OldBooking = old_apps.get_model("bookings", "Booking")
        OldBuilding = old_apps.get_model("rooms", "Building")
        OldTeam4Room = old_apps.get_model("rooms", "Room")
        OldUser = old_apps.get_model("accounts", "User")

        user = OldUser.objects.create(email="migrate-student@example.com")
        # R901 only exists in stand-in table; migration must copy it to rooms.Room.
        standin_only = StandInRoom.objects.create(
            room_id="R901",
            room_name="Legacy Study Room",
            building="ITC2",
            capacity=6,
            bookable=True,
        )
        # R902 already exists in Team 4's rooms.Room; migration must keep the Team 4 row.
        existing_building = OldBuilding.objects.create(
            building_id="B001", code="A", name="Building A"
        )
        OldTeam4Room.objects.create(
            room_id="R902",
            room_name="Team 4 Official Room",
            building=existing_building,
            capacity=20,
            bookable=True,
        )
        standin_shared = StandInRoom.objects.create(
            room_id="R902",
            room_name="Old Stand-In Name",
            building="A",
            capacity=10,
            bookable=True,
        )

        start = tomorrow_at(10)
        end = tomorrow_at(12)
        b1 = OldBooking.objects.create(
            room=standin_only, user=user, start=start, end=end, title="Kept from stand-in"
        )
        b2 = OldBooking.objects.create(
            room=standin_shared,
            user=user,
            start=tomorrow_at(13),
            end=tomorrow_at(14),
            title="Kept on existing Team 4 room",
        )

        executor.loader.build_graph()
        executor.migrate([("bookings", "0002_point_booking_room_to_rooms_room")])
        new_apps = executor.loader.project_state(
            [("bookings", "0002_point_booking_room_to_rooms_room")]
        ).apps

        with self.assertRaises(LookupError):
            new_apps.get_model("bookings", "Room")

        migrated_b1 = Booking.objects.select_related("room__building").get(pk=b1.pk)
        migrated_b2 = Booking.objects.select_related("room__building").get(pk=b2.pk)

        self.assertEqual(migrated_b1.room_id, "R901")
        self.assertEqual(migrated_b1.room.room_name, "Legacy Study Room")
        self.assertEqual(migrated_b1.room.building.code, "ITC2")
        self.assertEqual(migrated_b1.title, "Kept from stand-in")

        self.assertEqual(migrated_b2.room_id, "R902")
        self.assertEqual(migrated_b2.room.room_name, "Team 4 Official Room")
        self.assertEqual(migrated_b2.room.capacity, 20)
        self.assertEqual(migrated_b2.title, "Kept on existing Team 4 room")

        with self.assertRaises(ProtectedError):
            Room.objects.get(pk="R901").delete()
        with self.assertRaises(ProtectedError):
            Room.objects.get(pk="R902").delete()
