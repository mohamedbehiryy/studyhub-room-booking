"""S1-10: the booking form and page (R4, R5)."""

from datetime import date, time, timedelta
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.messages import get_messages
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.tests.helpers import make_user
from bookings.dependencies import SearchIntegrationPending
from bookings.forms import BookingForm

BERLIN = ZoneInfo("Europe/Berlin")


def values(**overrides):
    data = {"room_id": "R001", "date": "2026-12-01", "start_time": "10:00", "end_time": "12:00", "title": ""}
    data.update(overrides)
    return data


class FakeBookingError(Exception):
    pass


def service(error=None):
    create = Mock(side_effect=error) if error else Mock(return_value=Obj(id="b1"))
    return Obj(create_booking=create, BookingError=FakeBookingError)


class BookingFormTests(SimpleTestCase):
    def form(self, data):
        with timezone.override(BERLIN):
            form = BookingForm(data)
            form.is_valid()
            return form

    def test_valid_booking_becomes_aware_berlin_times(self):
        for day, hours in [("2026-12-01", 1), ("2027-07-01", 2)]:
            with self.subTest(day=day):
                form = self.form(values(date=day))
                self.assertTrue(form.is_valid(), form.errors)
                start, end = form.cleaned_data["start"], form.cleaned_data["end"]
                self.assertTrue(timezone.is_aware(start))
                self.assertEqual(start.utcoffset(), timedelta(hours=hours))
                self.assertEqual(start.astimezone(BERLIN).time(), time(10))
                self.assertEqual(end - start, timedelta(hours=2))

    def test_room_id_is_trimmed_and_upper_case(self):
        self.assertEqual(self.form(values(room_id=" r001 ")).cleaned_data["room_id"], "R001")

    def test_end_must_be_after_start(self):
        for end in ["10:00", "09:00"]:
            with self.subTest(end=end):
                form = self.form(values(end_time=end))
                self.assertFalse(form.is_valid())
                self.assertIn("end_time", form.errors)

    def test_required_and_invalid_fields(self):
        for field, value in [
            ("room_id", ""),
            ("room_id", "R" * 11),
            ("date", ""),
            ("date", "1.12.2026x"),
            ("start_time", ""),
            ("end_time", "25:00"),
            ("title", "x" * 201),
        ]:
            with self.subTest(field=field, value=value):
                self.assertIn(field, self.form(values(**{field: value})).errors)

    def test_title_is_optional(self):
        self.assertTrue(self.form(values(title="")).is_valid())

    def test_rejects_local_times_that_do_not_exist_or_occur_twice(self):
        for day, start in [("2027-03-28", "02:30"), ("2026-10-25", "02:30")]:
            with self.subTest(day=day):
                form = self.form(values(date=day, start_time=start, end_time="04:00"))
                self.assertIn("start_time", form.errors)


@override_settings(
    ROOT_URLCONF="bookings.tests.urls",
    INSTALLED_APPS=list(dict.fromkeys([*settings.INSTALLED_APPS, "bookings"])),
)
class BookPageTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        self.url = reverse("bookings:book")

    def test_login_required(self):
        self.client.logout()
        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response.url)

    def test_get_shows_form_with_room_from_link(self):
        response = self.client.get(self.url, {"room": "R002"})
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertEqual(response.context["form"]["room_id"].value(), "R002")
        self.assertContains(response, "csrfmiddlewaretoken")

    @patch("bookings.views.get_booking_service")
    def test_valid_booking_is_created_for_session_user(self, get_service):
        get_service.return_value = svc = service()
        response = self.client.post(self.url, {**values(title="Exam prep"), "user": "someone-else"})
        self.assertRedirects(response, self.url)
        svc.create_booking.assert_called_once()
        user, room_id, start, end, title = svc.create_booking.call_args.args
        self.assertEqual(user, self.user)
        self.assertEqual((room_id, title), ("R001", "Exam prep"))
        self.assertTrue(timezone.is_aware(start))
        self.assertEqual(start.astimezone(BERLIN).date(), date(2026, 12, 1))
        self.assertEqual((start.astimezone(BERLIN).hour, end.astimezone(BERLIN).hour), (10, 12))
        message = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertEqual(message, ["Room R001 is booked for Tue 01 Dec 2026, 10:00–12:00."])

    @patch("bookings.views.get_booking_service")
    def test_refused_booking_shows_the_reason_and_keeps_inputs(self, get_service):
        get_service.return_value = service(FakeBookingError("The room is already booked or blocked at this time."))
        response = self.client.post(self.url, values(title="Exam prep"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already booked or blocked")
        self.assertEqual(response.context["form"]["title"].value(), "Exam prep")
        self.assertFalse(list(get_messages(response.wsgi_request)))

    @patch("bookings.views.get_booking_service")
    def test_invalid_form_never_calls_the_service(self, get_service):
        response = self.client.post(self.url, values(end_time="09:00"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("end_time", response.context["form"].errors)
        get_service.assert_not_called()

    @patch("bookings.views.get_booking_service", side_effect=SearchIntegrationPending("internal name"))
    def test_missing_service_says_unavailable_and_books_nothing(self, get_service):
        response = self.client.post(self.url, values())
        self.assertContains(response, "temporarily unavailable", status_code=503)
        self.assertNotContains(response, "internal name", status_code=503)

    @patch("bookings.views.get_booking_service")
    def test_post_without_csrf_token_is_refused(self, get_service):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, values()).status_code, 403)
        get_service.assert_not_called()

    def test_other_methods_not_allowed(self):
        self.assertEqual(self.client.put(self.url).status_code, 405)
