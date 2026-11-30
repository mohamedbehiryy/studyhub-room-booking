"""Tests for S2-04: booking create/cancel events sent to Team 3."""

import sys
import unittest
import uuid
from datetime import timedelta
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from django.apps import apps

if not apps.is_installed("bookings"):
    raise unittest.SkipTest("Run with --settings=bookings.tests.settings to test bookings notifications.")

from django.contrib.auth.models import Group
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ROOM_ADMIN_GROUP, ensure_roles
from accounts.tests.helpers import make_user
from bookings import notifications, services
from bookings.data import get_data_layer
from bookings.features.my_bookings import (
    BookingCancellationForbiddenError,
    cancel_booking_for_user,
)
from bookings.models import Booking
from rooms.models import Building, Room


def tomorrow_at(hour):
    day = timezone.localtime() + timedelta(days=1)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0)


class _RollbackMarker(Exception):
    pass


class BookingNotificationTests(TestCase):
    def setUp(self):
        ensure_roles()
        self.building_a = Building.objects.create(
            building_id="B001",
            code="A",
            name="Building A",
        )
        self.building_b = Building.objects.create(
            building_id="B002",
            code="B",
            name="Building B",
        )
        self.room = Room.objects.create(
            room_id="R001",
            room_name="Seminar Room R001",
            building=self.building_a,
            capacity=10,
            bookable=True,
        )
        self.other_room = Room.objects.create(
            room_id="R002",
            room_name="Seminar Room R002",
            building=self.building_b,
            capacity=10,
            bookable=True,
        )
        self.user = make_user("anna@example.com")
        self.other_user = make_user("ben@example.com")
        self.third_user = make_user("clara@example.com")
        self.admin = make_user("admin@example.com")
        self.admin.groups.add(Group.objects.get(name=ROOM_ADMIN_GROUP))

    @patch("bookings.notifications.notify_team3")
    def test_create_booking_sends_expected_arguments(self, mock_notify):
        start, end = tomorrow_at(10), tomorrow_at(12)
        record = services.create_booking(self.user, "R001", start, end, "PM exam prep")

        mock_notify.assert_called_once_with(
            booking_id=record.id,
            user=self.user,
            start=start,
            end=end,
            room_name="Seminar Room R001",
            building="A",
            status="active",
            reason="",
        )
        self.assertIsInstance(mock_notify.call_args.kwargs["booking_id"], uuid.UUID)

    @patch("bookings.notifications.notify_team3")
    def test_refused_create_booking_never_notifies(self, mock_notify):
        services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        mock_notify.reset_mock()

        with self.assertRaises(services.BookingConflict):
            services.create_booking(self.other_user, "R001", tomorrow_at(11), tomorrow_at(12))

        mock_notify.assert_not_called()

    @patch("bookings.notifications.notify_team3")
    def test_single_cancel_sends_cancelled_event(self, mock_notify):
        start, end = tomorrow_at(10), tomorrow_at(12)
        record = services.create_booking(self.user, "R001", start, end)
        mock_notify.reset_mock()

        cancel_booking_for_user(get_data_layer(), self.user, record.id)

        mock_notify.assert_called_once_with(
            booking_id=record.id,
            user=self.user,
            start=start,
            end=end,
            room_name="Seminar Room R001",
            building="A",
            status="cancelled",
            reason="",
        )

    @patch("bookings.notifications.notify_team3")
    def test_refused_single_cancel_never_notifies(self, mock_notify):
        record = services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(12))
        mock_notify.reset_mock()

        with self.assertRaises(BookingCancellationForbiddenError):
            cancel_booking_for_user(get_data_layer(), self.other_user, record.id)

        mock_notify.assert_not_called()

    @patch("bookings.notifications.notify_team3")
    def test_bulk_admin_cancel_notifies_once_per_cancelled_booking(self, mock_notify):
        first = services.create_booking(self.user, "R001", tomorrow_at(9), tomorrow_at(10))
        second = services.create_booking(self.other_user, "R001", tomorrow_at(10), tomorrow_at(11))
        third = services.create_booking(self.third_user, "R001", tomorrow_at(11), tomorrow_at(12))
        # Outside block window and in a different room: must not be notified.
        services.create_booking(self.user, "R001", tomorrow_at(14), tomorrow_at(15))
        services.create_booking(self.other_user, "R002", tomorrow_at(10), tomorrow_at(11))
        mock_notify.reset_mock()

        cancelled = services.cancel_bookings_in_window(
            "R001", tomorrow_at(9), tomorrow_at(12), "Maintenance", self.admin
        )

        self.assertEqual([b.id for b in cancelled], [first.id, second.id, third.id])
        self.assertEqual(mock_notify.call_count, 3)
        expected = [
            dict(
                booking_id=first.id,
                user=self.user,
                start=first.start,
                end=first.end,
                room_name="Seminar Room R001",
                building="A",
                status="cancelled",
                reason="Maintenance",
            ),
            dict(
                booking_id=second.id,
                user=self.other_user,
                start=second.start,
                end=second.end,
                room_name="Seminar Room R001",
                building="A",
                status="cancelled",
                reason="Maintenance",
            ),
            dict(
                booking_id=third.id,
                user=self.third_user,
                start=third.start,
                end=third.end,
                room_name="Seminar Room R001",
                building="A",
                status="cancelled",
                reason="Maintenance",
            ),
        ]
        self.assertEqual([call.kwargs for call in mock_notify.call_args_list], expected)

    @override_settings(ROOT_URLCONF="bookings.tests.urls")
    @patch("bookings.notifications.notify_team3")
    def test_book_and_cancel_views_dispatch_events(self, mock_notify):
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        self.client.force_login(self.user)

        self.client.post(
            reverse("bookings:book"),
            {"room_id": "R001", "date": day, "start_time": "10:00", "end_time": "11:00", "title": ""},
        )
        booking = Booking.objects.get()
        self.assertEqual(mock_notify.call_count, 1)
        self.assertEqual(mock_notify.call_args.kwargs["booking_id"], booking.id)
        self.assertEqual(mock_notify.call_args.kwargs["status"], "active")

        self.client.post(reverse("bookings:cancel", args=[booking.id]))
        self.assertEqual(mock_notify.call_count, 2)
        self.assertEqual(mock_notify.call_args.kwargs["booking_id"], booking.id)
        self.assertEqual(mock_notify.call_args.kwargs["status"], "cancelled")

    def test_stub_logs_only_after_commit_and_not_on_rollback(self):
        with patch.object(notifications.apps, "is_installed", return_value=False):
            with self.assertLogs("bookings.notifications", "INFO") as logs:
                with self.captureOnCommitCallbacks(execute=True) as callbacks:
                    record = services.create_booking(
                        self.user, "R001", tomorrow_at(10), tomorrow_at(11)
                    )
                    # Callback is queued for commit, not fired inside the transaction.
                    self.assertEqual(len(callbacks), 0)
            self.assertEqual(len(callbacks), 1)
            self.assertTrue(any(str(record.id) in line for line in logs.output))

            # Rolled-back transaction must not fire the stub.
            with self.captureOnCommitCallbacks(execute=True) as rolled_back_callbacks:
                with self.assertRaises(_RollbackMarker):
                    with transaction.atomic():
                        services.create_booking(self.other_user, "R002", tomorrow_at(10), tomorrow_at(11))
                        raise _RollbackMarker()
            self.assertEqual(rolled_back_callbacks, [])
            self.assertFalse(Booking.objects.filter(room_id="R002").exists())

    def test_team3_error_is_logged_and_booking_still_succeeds(self):
        def failing_record(**_kwargs):
            raise RuntimeError("Team 3 unavailable")

        fake_services = ModuleType("calendar_notifications.services")
        fake_services.record_booking_after_commit = failing_record

        with patch.object(notifications.apps, "is_installed", return_value=True):
            with patch.dict(sys.modules, {"calendar_notifications.services": fake_services}):
                with self.assertLogs("bookings.notifications", "ERROR") as logs:
                    record = services.create_booking(
                        self.user, "R001", tomorrow_at(10), tomorrow_at(11)
                    )
                self.assertTrue(Booking.objects.filter(pk=record.id, status="active").exists())
                self.assertTrue(any(str(record.id) in line for line in logs.output))

                with self.assertLogs("bookings.notifications", "ERROR") as cancel_logs:
                    cancel_booking_for_user(get_data_layer(), self.user, record.id)
                self.assertTrue(Booking.objects.filter(pk=record.id, status="cancelled").exists())
                self.assertTrue(any(str(record.id) in line for line in cancel_logs.output))

    @patch("bookings.notifications.notify_team3")
    def test_building_object_is_converted_to_string(self, mock_notify):
        class FakeBuilding:
            def __str__(self):
                return "ITC2"

        booking = SimpleNamespace(
            pk=uuid.uuid4(),
            user=self.user,
            start=tomorrow_at(10),
            end=tomorrow_at(11),
            status="active",
        )
        fake_room = SimpleNamespace(room_name="Room ITC2 1.05", building=FakeBuilding())
        notifications.notify_booking_event(booking, room=fake_room)

        self.assertEqual(mock_notify.call_args.kwargs["building"], "ITC2")
        self.assertIs(type(mock_notify.call_args.kwargs["building"]), str)


@unittest.skipUnless(
    apps.is_installed("calendar_notifications"),
    "Run with TEAM5_TEST_PARTNER_APPS=rooms,bookings,calendar_notifications to test against Team 3's real module.",
)
class Team3RealIntegrationTests(TestCase):
    def setUp(self):
        ensure_roles()
        self.building_a = Building.objects.create(
            building_id="B001",
            code="A",
            name="Building A",
        )
        self.room = Room.objects.create(
            room_id="R001",
            room_name="Seminar Room R001",
            building=self.building_a,
            capacity=10,
            bookable=True,
        )
        self.user = make_user("anna@example.com")
        self.other_user = make_user("ben@example.com")
        self.admin = make_user("admin@example.com")
        self.admin.groups.add(Group.objects.get(name=ROOM_ADMIN_GROUP))

    def test_create_and_cancel_updates_real_team3_calendar_and_drops_reminder(self):
        from calendar_notifications.models import CalendarEntry, Notification
        from calendar_notifications.reminders import run_reminder_cycle

        start, end = tomorrow_at(10), tomorrow_at(12)
        with self.captureOnCommitCallbacks(execute=True):
            record = services.create_booking(self.user, "R001", start, end, "PM exam prep")

        entry = CalendarEntry.objects.get(
            source=CalendarEntry.Source.BOOKING, source_id=str(record.id)
        )
        self.assertEqual(entry.status, CalendarEntry.Status.CONFIRMED)
        self.assertEqual(entry.location, "Seminar Room R001, A")
        self.assertEqual(list(entry.participants.all()), [self.user])
        self.assertTrue(
            Notification.objects.filter(
                user=self.user, entry=entry, kind="booking.created", title="Room booked"
            ).exists()
        )

        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking_for_user(get_data_layer(), self.user, record.id)

        entry.refresh_from_db()
        self.assertEqual(entry.status, CalendarEntry.Status.CANCELLED)
        self.assertTrue(
            Notification.objects.filter(
                user=self.user, entry=entry, kind="booking.cancelled", title="Booking cancelled"
            ).exists()
        )
        # Cancelled booking must not fire a 15-minute reminder.
        run_reminder_cycle(start - timedelta(minutes=15))
        self.assertFalse(Notification.objects.filter(kind="reminder").exists())

    def test_bulk_admin_cancel_notifies_every_affected_user_with_reason(self):
        from calendar_notifications.models import CalendarEntry, Notification

        with self.captureOnCommitCallbacks(execute=True):
            first = services.create_booking(self.user, "R001", tomorrow_at(9), tomorrow_at(10))
            second = services.create_booking(self.other_user, "R001", tomorrow_at(10), tomorrow_at(11))
            kept = services.create_booking(self.user, "R001", tomorrow_at(14), tomorrow_at(15))

        with self.captureOnCommitCallbacks(execute=True):
            services.cancel_bookings_in_window(
                "R001", tomorrow_at(9), tomorrow_at(12), "Maintenance", self.admin
            )

        for affected_id, affected_user in ((first.id, self.user), (second.id, self.other_user)):
            entry = CalendarEntry.objects.get(
                source=CalendarEntry.Source.BOOKING, source_id=str(affected_id)
            )
            self.assertEqual(entry.status, CalendarEntry.Status.CANCELLED)
            cancel_note = Notification.objects.get(
                user=affected_user, entry=entry, kind="booking.cancelled"
            )
            self.assertIn("Reason: Maintenance.", cancel_note.message)

        kept_entry = CalendarEntry.objects.get(
            source=CalendarEntry.Source.BOOKING, source_id=str(kept.id)
        )
        self.assertEqual(kept_entry.status, CalendarEntry.Status.CONFIRMED)

    def test_rolled_back_booking_creates_no_team3_entry(self):
        from calendar_notifications.models import CalendarEntry, Notification

        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(_RollbackMarker):
                with transaction.atomic():
                    services.create_booking(self.user, "R001", tomorrow_at(10), tomorrow_at(11))
                    raise _RollbackMarker()

        self.assertFalse(Booking.objects.exists())
        self.assertFalse(CalendarEntry.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_team3_exception_after_commit_is_logged_and_booking_persists(self):
        from calendar_notifications.models import CalendarEntry

        with patch(
            "calendar_notifications.services.record_booking",
            side_effect=RuntimeError("simulated Team 3 failure"),
        ):
            with self.assertLogs("studyhub", "ERROR"):
                with self.captureOnCommitCallbacks(execute=True):
                    record = services.create_booking(
                        self.user, "R001", tomorrow_at(10), tomorrow_at(11)
                    )

        self.assertTrue(Booking.objects.filter(pk=record.id, status="active").exists())
        self.assertFalse(CalendarEntry.objects.exists())
