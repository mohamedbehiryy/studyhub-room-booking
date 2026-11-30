"""Tests for R12 (My upcoming bookings page) and R13 (Cancel eligible booking)."""

import unittest
from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test bookings views.")

import uuid
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.tests.helpers import make_user
from bookings.dependencies import SearchIntegrationPending
from bookings.models import Booking
from rooms.models import Building, Room

BERLIN = ZoneInfo("Europe/Berlin")
FIXED_NOW = datetime(2026, 11, 22, 10, 0, tzinfo=BERLIN)


@override_settings(
    ROOT_URLCONF="bookings.tests.urls",
    INSTALLED_APPS=list(dict.fromkeys([*settings.INSTALLED_APPS, "rooms", "bookings"])),
)
class MyBookingsAndCancelTests(TestCase):
    def setUp(self):
        self.student = make_user(email="student1@example.com")
        self.other_student = make_user(email="student2@example.com")
        self.admin_user = make_user(email="roomadmin@example.com")
        perm = Permission.objects.get(
            content_type__app_label="accounts",
            codename="access_room_administration",
        )
        self.admin_user.user_permissions.add(perm)

        self.building = Building.objects.create(
            building_id="B001",
            code="I",
            name="Building I",
        )
        self.room = Room.objects.create(
            room_id="I101",
            room_name="Seminar Room I101",
            building=self.building,
            capacity=30,
            bookable=True,
        )

    def _create_booking(
        self,
        *,
        user=None,
        start=None,
        duration_hours=1,
        status=Booking.Status.ACTIVE,
        title="Study session",
        booking_id=None,
    ) -> Booking:
        owner = user or self.student
        start_dt = start or (FIXED_NOW + timedelta(hours=2))
        end_dt = start_dt + timedelta(hours=duration_hours)
        kwargs = {
            "room": self.room,
            "user": owner,
            "start": start_dt,
            "end": end_dt,
            "status": status,
            "title": title,
        }
        if booking_id is not None:
            kwargs["id"] = booking_id
        if status == Booking.Status.CANCELLED:
            kwargs["cancelled_at"] = FIXED_NOW - timedelta(minutes=30)
        return Booking.objects.create(**kwargs)

    # --- R12: My upcoming bookings page (#19) ---

    def test_my_bookings_requires_login(self):
        response = self.client.get(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_my_bookings_post_disallowed(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 405)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_my_bookings_filters_ownership_status_and_time_boundary(self, _mock_now):
        # Included: active and strictly after FIXED_NOW
        later = self._create_booking(
            start=FIXED_NOW + timedelta(hours=3),
            title="Later session",
        )
        sooner = self._create_booking(
            start=FIXED_NOW + timedelta(hours=1),
            title="Sooner session",
        )
        # Excluded: starts exactly at FIXED_NOW (boundary -> already started)
        exact_now = self._create_booking(
            start=FIXED_NOW,
            title="Exact boundary session",
        )
        # Excluded: started in the past
        past = self._create_booking(
            start=FIXED_NOW - timedelta(hours=1),
            title="Past session",
        )
        # Excluded: cancelled future booking
        cancelled = self._create_booking(
            start=FIXED_NOW + timedelta(hours=4),
            status=Booking.Status.CANCELLED,
            title="Cancelled session",
        )
        # Excluded: another user's active future booking
        other = self._create_booking(
            user=self.other_student,
            start=FIXED_NOW + timedelta(hours=2),
            title="Other student session",
        )

        self.client.force_login(self.student)
        response = self.client.get(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertTemplateUsed(response, "bookings/my_bookings.html")

        returned_ids = [b.id for b in response.context["bookings"]]
        self.assertEqual(returned_ids, [sooner.id, later.id])
        self.assertNotIn(exact_now.id, returned_ids)
        self.assertNotIn(past.id, returned_ids)
        self.assertNotIn(cancelled.id, returned_ids)
        self.assertNotIn(other.id, returned_ids)

        self.assertContains(response, "Sooner session")
        self.assertContains(response, "Later session")
        self.assertNotContains(response, "Exact boundary session")
        self.assertNotContains(response, "Past session")
        self.assertNotContains(response, "Cancelled session")
        self.assertNotContains(response, "Other student session")

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_my_bookings_orders_by_start_then_id(self, _mock_now):
        same_start = FIXED_NOW + timedelta(hours=2)
        id_high = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
        id_low = uuid.UUID("00000000-0000-4000-8000-000000000001")

        b_high = self._create_booking(start=same_start, booking_id=id_high, title="Second tie")
        b_low = self._create_booking(start=same_start, booking_id=id_low, title="First tie")

        self.client.force_login(self.student)
        response = self.client.get(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([b.id for b in response.context["bookings"]], [b_low.id, b_high.id])

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_my_bookings_empty_state(self, _mock_now):
        self.client.force_login(self.student)
        response = self.client.get(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bookings"], [])
        self.assertContains(response, "You have no upcoming bookings.")

    @patch(
        "bookings.views.get_data_layer",
        side_effect=SearchIntegrationPending("internal"),
    )
    def test_my_bookings_missing_data_layer_returns_503(self, _mock_layer):
        self.client.force_login(self.student)
        response = self.client.get(reverse("bookings:my_bookings"))
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "temporarily unavailable", status_code=503)

    # --- R13: Cancel eligible booking (#20) ---

    def test_cancel_requires_login(self):
        booking = self._create_booking()
        response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_cancel_get_disallowed(self):
        booking = self._create_booking()
        self.client.force_login(self.student)
        response = self.client.get(reverse("bookings:cancel", args=[booking.id]))
        self.assertEqual(response.status_code, 405)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_owner_can_cancel_active_future_booking_and_keeps_record(self, _mock_now):
        booking = self._create_booking(user=self.student, start=FIXED_NOW + timedelta(hours=1))
        self.client.force_login(self.student)

        response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
        self.assertRedirects(response, reverse("bookings:my_bookings"))

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertEqual(booking.cancelled_at, FIXED_NOW)
        self.assertTrue(Booking.objects.filter(pk=booking.id).exists())

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_room_admin_can_cancel_another_users_active_future_booking(self, _mock_now):
        booking = self._create_booking(user=self.student, start=FIXED_NOW + timedelta(hours=1))
        self.client.force_login(self.admin_user)

        response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
        self.assertRedirects(response, reverse("bookings:my_bookings"))

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertEqual(booking.cancelled_at, FIXED_NOW)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_non_owner_student_gets_403(self, _mock_now):
        booking = self._create_booking(user=self.student, start=FIXED_NOW + timedelta(hours=1))
        self.client.force_login(self.other_student)

        response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
        self.assertEqual(response.status_code, 403)

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.ACTIVE)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_missing_booking_id_returns_404(self, _mock_now):
        self.client.force_login(self.student)
        for missing_id in [uuid.uuid4(), "not-a-valid-uuid"]:
            with self.subTest(missing_id=missing_id):
                response = self.client.post(reverse("bookings:cancel", args=[missing_id]))
                self.assertEqual(response.status_code, 404)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_already_cancelled_booking_returns_409_for_owner_and_admin(self, _mock_now):
        booking = self._create_booking(
            user=self.student,
            start=FIXED_NOW + timedelta(hours=2),
            status=Booking.Status.CANCELLED,
        )
        for actor in [self.student, self.admin_user]:
            with self.subTest(actor=actor.email):
                self.client.force_login(actor)
                response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
                self.assertEqual(response.status_code, 409)

    @patch("bookings.views.timezone.now", return_value=FIXED_NOW)
    def test_already_started_and_exact_boundary_return_409_for_owner_and_admin(self, _mock_now):
        exact_now = self._create_booking(user=self.student, start=FIXED_NOW)
        in_past = self._create_booking(
            user=self.student,
            start=FIXED_NOW - timedelta(minutes=1),
        )
        for booking in [exact_now, in_past]:
            for actor in [self.student, self.admin_user]:
                with self.subTest(start=booking.start, actor=actor.email):
                    self.client.force_login(actor)
                    response = self.client.post(reverse("bookings:cancel", args=[booking.id]))
                    self.assertEqual(response.status_code, 409)
                    booking.refresh_from_db()
                    self.assertEqual(booking.status, Booking.Status.ACTIVE)
