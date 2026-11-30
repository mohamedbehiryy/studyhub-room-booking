"""The bookings interface behaves as written in docs/interfaces.md ("Bookings")."""

import unittest
import uuid
from dataclasses import fields
from datetime import timedelta

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test the bookings services.")

from django.contrib.auth.models import AnonymousUser, Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ROOM_ADMIN_GROUP, ensure_roles
from accounts.tests.helpers import make_user
from bookings import services
from bookings.models import Booking
from rooms.models import Building, Room
from bookings.services import (
    BookingConflict,
    BookingTooLong,
    InvalidTimes,
    NotAllowed,
    RoomNotBookable,
    RoomNotFound,
    StartInPast,
    TooManyActiveBookings,
)


def tomorrow_at(hour):
    day = timezone.localtime() + timedelta(days=1)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0)


class StubTestCase(TestCase):
    def setUp(self):
        self.building = Building.objects.create(building_id="B001", code="A", name="Building A")
        # Real IDs from Team 4's rooms.json. R007 is not bookable.
        for room_id, bookable in {"R001": True, "R002": True, "R003": True, "R007": False}.items():
            Room.objects.create(
                room_id=room_id,
                room_name=room_id,
                building=self.building,
                capacity=10,
                bookable=bookable,
            )
        self.user = make_user()

    def add_booking_from_now(self, start_hours, end_hours, room_id="R001"):
        """Insert a booking the public functions refuse to create (one in the past)."""
        now = timezone.now()
        return Booking.objects.create(
            room_id=room_id, user=self.user,
            start=now + timedelta(hours=start_hours), end=now + timedelta(hours=end_hours),
        )


class CreateAndCheckTests(StubTestCase):
    def test_create_returns_an_active_booking_with_a_uuid(self):
        booking = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12), "Exam prep")
        self.assertIsInstance(booking.id, uuid.UUID)
        self.assertEqual((booking.room_id, booking.user_id, booking.status), ("R001", self.user.pk, "active"))
        self.assertTrue(timezone.is_aware(booking.created_at))
        self.assertIsNone(booking.cancelled_at)

    def test_check_booking_saves_nothing(self):
        self.assertIsNone(services.check_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(11)))
        self.assertEqual(services.find_conflicts("R001", tomorrow_at(10), tomorrow_at(11)), [])

    def test_each_rule_raises_its_documented_error(self):
        cases = [
            (AnonymousUser(), "R001", tomorrow_at(10), tomorrow_at(11), NotAllowed),
            (self.user, "R001", tomorrow_at(10).replace(tzinfo=None), tomorrow_at(11), InvalidTimes),
            (self.user, "R001", tomorrow_at(11), tomorrow_at(11), InvalidTimes),
            (self.user, "R999", tomorrow_at(10), tomorrow_at(11), RoomNotFound),
            (self.user, "R007", tomorrow_at(10), tomorrow_at(11), RoomNotBookable),
            (self.user, "R001", timezone.now() - timedelta(hours=1), timezone.now() + timedelta(minutes=30), StartInPast),
            (self.user, "R001", tomorrow_at(10), tomorrow_at(12) + timedelta(minutes=1), BookingTooLong),
        ]
        for user, room_id, start, end, error in cases:
            with self.subTest(error=error.__name__):
                with self.assertRaises(error) as raised:
                    services.check_booking(user, room_id, start, end)
                self.assertEqual(raised.exception.code, error.code)
                with self.assertRaises(error):
                    services.create_booking(user, room_id, start, end)

    def test_overlap_is_a_conflict_but_back_to_back_is_not(self):
        services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        other = make_user("sam@example.com")
        with self.assertRaises(BookingConflict):
            services.create_booking(other, "R001", tomorrow_at(11), tomorrow_at(13))
        services.create_booking(other, "R001", tomorrow_at(12), tomorrow_at(14))
        services.create_booking(other, "R002", tomorrow_at(10), tomorrow_at(12))

    def test_a_fourth_active_upcoming_booking_is_refused(self):
        self.add_booking_from_now(-3, -2)  # already over: doesn't count
        for hour in (8, 10, 12):
            services.create_booking(self.user, "R002", tomorrow_at(hour), tomorrow_at(hour + 1))
        with self.assertRaises(TooManyActiveBookings):
            services.create_booking(self.user, "R003", tomorrow_at(15), tomorrow_at(16))


class FindConflictsTests(StubTestCase):
    def test_returns_what_is_in_the_way(self):
        booking = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        conflicts = services.find_conflicts("R001", tomorrow_at(11), tomorrow_at(13))
        self.assertEqual(conflicts, [services.Conflict("booking", booking.start, booking.end)])
        self.assertEqual(services.find_conflicts("R001", tomorrow_at(12), tomorrow_at(13)), [])
        self.assertEqual(services.find_conflicts("R001", tomorrow_at(11), tomorrow_at(13), booking.id), [])

    def test_bad_input_raises(self):
        with self.assertRaises(InvalidTimes):
            services.find_conflicts("R001", tomorrow_at(12), tomorrow_at(10))
        with self.assertRaises(RoomNotFound):
            services.find_conflicts("R999", tomorrow_at(10), tomorrow_at(12))


class AdminBlockTests(StubTestCase):
    def setUp(self):
        super().setUp()
        ensure_roles()
        self.admin = make_user("admin@example.com")
        self.admin.groups.add(Group.objects.get(name=ROOM_ADMIN_GROUP))

    def test_lists_and_cancels_only_future_overlapping_active_bookings(self):
        inside = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        adjacent = services.create_booking(self.user, "R001", tomorrow_at(14), tomorrow_at(15))
        other_room = services.create_booking(self.user, "R002", tomorrow_at(10), tomorrow_at(12))
        started = self.add_booking_from_now(-1, 1)
        block_start, block_end = timezone.now() - timedelta(hours=2), tomorrow_at(14)

        affected = services.list_bookings_in_window("R001", block_start, block_end)
        self.assertEqual([booking.id for booking in affected], [inside.id])

        cancelled = services.cancel_bookings_in_window("R001", block_start, block_end, "Maintenance", self.admin)
        self.assertEqual([(booking.id, booking.status) for booking in cancelled], [(inside.id, "cancelled")])
        self.assertTrue(timezone.is_aware(cancelled[0].cancelled_at))
        for kept in (adjacent, other_room, started):
            self.assertEqual(Booking.objects.get(pk=kept.id).status, "active")
        self.assertEqual(services.find_conflicts("R001", tomorrow_at(10), tomorrow_at(12)), [])

    def test_only_room_administrators_can_cancel(self):
        booking = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        for user in (self.user, AnonymousUser()):
            with self.subTest(user=str(user)), self.assertRaises(NotAllowed):
                services.cancel_bookings_in_window("R001", tomorrow_at(9), tomorrow_at(13), "Exam", user)
        self.assertEqual(Booking.objects.get(pk=booking.id).status, "active")


class StatisticsTests(StubTestCase):
    def test_returns_active_and_cancelled_bookings_without_personal_data(self):
        ensure_roles()
        admin = make_user("admin@example.com")
        admin.groups.add(Group.objects.get(name=ROOM_ADMIN_GROUP))
        first = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12), "Private title")
        second = services.create_booking(self.user, "R002", tomorrow_at(13), tomorrow_at(14))
        services.cancel_bookings_in_window("R001", tomorrow_at(9), tomorrow_at(13), "Exam", admin)

        rows = services.list_bookings_for_statistics(tomorrow_at(0), tomorrow_at(23))

        self.assertEqual([(row.id, row.status) for row in rows], [(first.id, "cancelled"), (second.id, "active")])
        self.assertEqual(
            [field.name for field in fields(services.BookingStatistic)],
            ["id", "room_id", "start", "end", "status", "created_at", "cancelled_at"],
        )


class DatabaseTests(StubTestCase):
    def test_created_booking_is_saved_with_the_model(self):
        record = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12), "Exam prep")
        booking = Booking.objects.get(pk=record.id)
        self.assertEqual((booking.room_id, booking.user, booking.title), ("R001", self.user, "Exam prep"))
        self.assertEqual((booking.start, booking.end), (tomorrow_at(10), tomorrow_at(12)))
        self.assertEqual(record.created_at, booking.created_at)

    def test_refused_booking_saves_nothing(self):
        services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        with self.assertRaises(BookingConflict):
            services.create_booking(make_user("sam@example.com"), "R001", tomorrow_at(11), tomorrow_at(12))
        self.assertEqual(Booking.objects.count(), 1)

    def test_a_cancelled_booking_frees_the_slot(self):
        record = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        Booking.objects.get(pk=record.id).cancel()
        self.assertEqual(services.find_conflicts("R001", tomorrow_at(10), tomorrow_at(12)), [])
        services.create_booking(make_user("sam@example.com"), "R001", tomorrow_at(10), tomorrow_at(12))

    def test_cancelled_bookings_do_not_count_towards_the_limit(self):
        for hour in (8, 10, 12):
            record = services.create_booking(self.user, "R002", tomorrow_at(hour), tomorrow_at(hour + 1))
        Booking.objects.get(pk=record.id).cancel()
        services.create_booking(self.user, "R003", tomorrow_at(15), tomorrow_at(16))

    def test_records_are_plain_values_not_the_model(self):
        record = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        self.assertIsInstance(record, services.BookingRecord)
        self.assertIs(type(record.status), str)
        self.assertEqual(record.status, "active")


@override_settings(ROOT_URLCONF="bookings.tests.urls")
class BookPageJourneyTests(StubTestCase):
    """The booking page saves through create_booking, no mocks."""

    def post(self, room_id="R001", start="10:00", end="12:00"):
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        values = {"room_id": room_id, "date": day, "start_time": start, "end_time": end, "title": ""}
        return self.client.post(reverse("bookings:book"), values, follow=True)

    def test_book_then_same_slot_is_refused(self):
        self.client.force_login(self.user)
        response = self.post()
        self.assertContains(response, "Room R001 is booked for")
        booking = Booking.objects.get()
        self.assertEqual((booking.user, booking.room_id), (self.user, "R001"))
        self.client.force_login(make_user("sam@example.com"))
        response = self.post(start="11:00", end="12:00")
        self.assertContains(response, "already booked or blocked")
        self.assertEqual(Booking.objects.count(), 1)

    def test_booked_room_shows_on_my_bookings_and_can_be_cancelled(self):
        self.client.force_login(self.user)
        self.post()
        booking = Booking.objects.get()
        self.assertContains(self.client.get(reverse("bookings:my_bookings")), "R001")
        self.client.post(reverse("bookings:cancel", args=[booking.id]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "cancelled")
        self.client.force_login(make_user("sam@example.com"))
        self.assertContains(self.post(), "Room R001 is booked for")
