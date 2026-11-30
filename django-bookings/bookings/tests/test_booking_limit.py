"""S3-03 (R6): limit of 3 active upcoming bookings per user."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test booking limits.")

from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ROOM_ADMIN_GROUP, ensure_roles
from accounts.tests.helpers import make_user
from bookings import services
from bookings.data import get_data_layer
from bookings.features.my_bookings import cancel_booking_for_user
from bookings.models import Booking
from bookings.services import MAX_ACTIVE_BOOKINGS, TooManyActiveBookings
from rooms.models import Building, Room

BERLIN = ZoneInfo("Europe/Berlin")


def slot_on_day(days_ahead, start_hour, end_hour):
    day = timezone.localtime() + timedelta(days=days_ahead)
    start = day.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    end = day.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    return start, end


class BookingLimitServiceTests(TestCase):
    def setUp(self):
        self.building = Building.objects.create(
            building_id="B001",
            code="A",
            name="Building A",
        )
        for room_id in ("R001", "R002", "R003"):
            Room.objects.create(
                room_id=room_id,
                room_name=room_id,
                building=self.building,
                capacity=10,
                bookable=True,
            )
        self.user = make_user("student@example.com")

    def create_upcoming(self, user, room_id, start_hour, end_hour, days_ahead=1):
        start, end = slot_on_day(days_ahead, start_hour, end_hour)
        return services.create_booking(user, room_id, start, end)

    def test_policy_constant_and_error_metadata(self):
        self.assertEqual(MAX_ACTIVE_BOOKINGS, 3)
        error = TooManyActiveBookings()
        self.assertEqual(error.code, "too_many_bookings")
        self.assertIn(str(MAX_ACTIVE_BOOKINGS), str(error))

    def test_two_active_bookings_allows_third(self):
        self.create_upcoming(self.user, "R001", 8, 9)
        self.create_upcoming(self.user, "R002", 10, 11)

        third_start, third_end = slot_on_day(1, 12, 13)
        self.assertIsNone(services.check_booking(self.user, "R003", third_start, third_end))
        third = services.create_booking(self.user, "R003", third_start, third_end)

        self.assertEqual(third.status, "active")
        self.assertEqual(
            Booking.objects.filter(user=self.user, status=Booking.Status.ACTIVE).count(),
            3,
        )

    def test_three_active_bookings_refuses_fourth_and_saves_nothing(self):
        for hour in (8, 10, 12):
            self.create_upcoming(self.user, "R001", hour, hour + 1)

        fourth_start, fourth_end = slot_on_day(1, 14, 15)
        with self.assertRaises(TooManyActiveBookings) as check_ctx:
            services.check_booking(self.user, "R002", fourth_start, fourth_end)
        self.assertEqual(check_ctx.exception.code, "too_many_bookings")
        self.assertIn("3 active upcoming bookings", str(check_ctx.exception))

        with self.assertRaises(TooManyActiveBookings) as create_ctx:
            services.create_booking(self.user, "R002", fourth_start, fourth_end)
        self.assertEqual(create_ctx.exception.code, "too_many_bookings")
        self.assertEqual(Booking.objects.count(), 3)

    def test_past_bookings_and_exact_end_at_now_do_not_count(self):
        fixed_now = datetime(2026, 12, 1, 12, 0, tzinfo=BERLIN)
        # Ended well before now
        Booking.objects.create(
            room_id="R001",
            user=self.user,
            start=fixed_now - timedelta(hours=3),
            end=fixed_now - timedelta(hours=2),
        )
        # Ended right at now (end == now does not satisfy end > now)
        Booking.objects.create(
            room_id="R001",
            user=self.user,
            start=fixed_now - timedelta(hours=1),
            end=fixed_now,
        )

        with patch("bookings.services.timezone.now", return_value=fixed_now):
            for offset in (1, 3, 5):
                services.create_booking(
                    self.user,
                    "R002",
                    fixed_now + timedelta(hours=offset),
                    fixed_now + timedelta(hours=offset + 1),
                )
            with self.assertRaises(TooManyActiveBookings):
                services.create_booking(
                    self.user,
                    "R003",
                    fixed_now + timedelta(hours=7),
                    fixed_now + timedelta(hours=8),
                )

        self.assertEqual(Booking.objects.filter(user=self.user).count(), 5)

    def test_ongoing_active_booking_counts_towards_limit(self):
        fixed_now = datetime(2026, 12, 1, 12, 0, tzinfo=BERLIN)
        # Started in the past, ends after now -> still active and counts.
        Booking.objects.create(
            room_id="R001",
            user=self.user,
            start=fixed_now - timedelta(minutes=30),
            end=fixed_now + timedelta(minutes=30),
        )

        with patch("bookings.services.timezone.now", return_value=fixed_now):
            services.create_booking(
                self.user, "R002", fixed_now + timedelta(hours=1), fixed_now + timedelta(hours=2)
            )
            services.create_booking(
                self.user, "R002", fixed_now + timedelta(hours=3), fixed_now + timedelta(hours=4)
            )
            with self.assertRaises(TooManyActiveBookings):
                services.create_booking(
                    self.user, "R003", fixed_now + timedelta(hours=5), fixed_now + timedelta(hours=6)
                )

        self.assertEqual(Booking.objects.filter(user=self.user).count(), 3)

    def test_cancelling_booking_frees_slot_right_away(self):
        first = self.create_upcoming(self.user, "R001", 8, 9)
        self.create_upcoming(self.user, "R001", 10, 11)
        self.create_upcoming(self.user, "R001", 12, 13)

        fourth_start, fourth_end = slot_on_day(1, 14, 15)
        with self.assertRaises(TooManyActiveBookings):
            services.create_booking(self.user, "R002", fourth_start, fourth_end)

        cancel_booking_for_user(get_data_layer(), self.user, first.id)

        self.assertIsNone(services.check_booking(self.user, "R002", fourth_start, fourth_end))
        replacement = services.create_booking(self.user, "R002", fourth_start, fourth_end)
        self.assertEqual(replacement.status, "active")

        fifth_start, fifth_end = slot_on_day(1, 16, 17)
        with self.assertRaises(TooManyActiveBookings):
            services.create_booking(self.user, "R003", fifth_start, fifth_end)

    def test_limit_applies_per_user_independently(self):
        other_user = make_user("other@example.com")
        for hour in (8, 10, 12):
            self.create_upcoming(self.user, "R001", hour, hour + 1)

        with self.assertRaises(TooManyActiveBookings):
            self.create_upcoming(self.user, "R002", 14, 15)

        for hour in (8, 10, 12):
            self.create_upcoming(other_user, "R002", hour, hour + 1)
        with self.assertRaises(TooManyActiveBookings):
            self.create_upcoming(other_user, "R003", 14, 15)

        self.assertEqual(Booking.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Booking.objects.filter(user=other_user).count(), 3)

    def test_admins_are_not_exempt_from_limit(self):
        ensure_roles()
        room_admin = make_user("room-admin@example.com")
        room_admin.groups.add(Group.objects.get(name=ROOM_ADMIN_GROUP))
        superuser = make_user("super@example.com", is_staff=True, is_superuser=True)

        for admin_user, room_id in ((room_admin, "R001"), (superuser, "R002")):
            with self.subTest(user=admin_user.email):
                for hour in (8, 10, 12):
                    self.create_upcoming(admin_user, room_id, hour, hour + 1)
                with self.assertRaises(TooManyActiveBookings):
                    self.create_upcoming(admin_user, "R003", 14, 15)
                self.assertEqual(Booking.objects.filter(user=admin_user).count(), 3)


@override_settings(ROOT_URLCONF="bookings.tests.urls")
class BookingLimitPageTests(TestCase):
    def setUp(self):
        self.building = Building.objects.create(
            building_id="B001",
            code="A",
            name="Building A",
        )
        for room_id in ("R001", "R002", "R003"):
            Room.objects.create(
                room_id=room_id,
                room_name=room_id,
                building=self.building,
                capacity=10,
                bookable=True,
            )
        self.user = make_user("ui-student@example.com")
        self.client.force_login(self.user)

    def post_booking(self, room_id="R003", start="14:00", end="15:00", title="Study session"):
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        return self.client.post(
            reverse("bookings:book"),
            {
                "room_id": room_id,
                "date": day,
                "start_time": start,
                "end_time": end,
                "title": title,
            },
            follow=True,
        )

    def test_book_page_refuses_fourth_booking_and_allows_after_cancel(self):
        created = [
            services.create_booking(self.user, "R001", *slot_on_day(2, hour, hour + 1))
            for hour in (8, 10, 12)
        ]

        refused = self.post_booking(room_id="R003", start="14:00", end="15:00", title="Fourth try")
        self.assertEqual(refused.status_code, 200)
        self.assertContains(refused, "already has 3 active upcoming bookings")
        self.assertContains(refused, "Fourth try")
        self.assertEqual(Booking.objects.filter(user=self.user).count(), 3)

        cancel_response = self.client.post(reverse("bookings:cancel", args=[created[0].id]), follow=True)
        self.assertEqual(cancel_response.status_code, 200)

        accepted = self.post_booking(room_id="R003", start="14:00", end="15:00", title="After cancel")
        self.assertContains(accepted, "Room R003 is booked for")
        self.assertEqual(
            Booking.objects.filter(user=self.user, status=Booking.Status.ACTIVE).count(),
            3,
        )
        self.assertEqual(
            Booking.objects.filter(user=self.user, status=Booking.Status.CANCELLED).count(),
            1,
        )
