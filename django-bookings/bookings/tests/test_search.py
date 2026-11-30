from datetime import datetime, timedelta
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from accounts.tests.helpers import make_user
from bookings.dependencies import SearchIntegrationPending
from bookings.features.search import find_free_rooms, search_rooms
from bookings.forms import FreeRoomSearchForm


def data():
    rooms = [
        Obj(id=i, name=n, building=b, capacity=10, bookable=ok)
        for i, n, b, ok in [
            ("z", "Zulu", "South", True),
            ("b", "alpha", "North", True),
            ("a", "ALPHA", "South", True),
            ("s", "Straße", "East", True),
            ("x", "Closed", "North", False),
        ]
    ]
    return Obj(list_rooms=Mock(return_value=rooms))


class SearchTests(SimpleTestCase):
    def test_matching_order_and_empty_queries(self):
        for q, expected in [
            ("", ["a", "b", "s", "z"]),
            ("  ", ["a", "b", "s", "z"]),
            (" aLp ", ["a", "b"]),
            (" ORT ", ["b"]),
            ("south", ["a", "z"]),
            ("STRASSE", ["s"]),
            ("closed", []),
            ("missing", []),
        ]:
            with self.subTest(q=q):
                self.assertEqual([r.id for r in search_rooms(data(), q)], expected)

    def test_does_not_mutate_source(self):
        layer = data()
        rooms = layer.list_rooms()
        before = [vars(r).copy() for r in rooms]
        search_rooms(layer, "alpha")
        self.assertEqual([vars(r) for r in rooms], before)

    def test_free_search_delegates_only_matching_rooms_to_checker(self):
        layer = data()
        start = datetime(2026, 11, 22, 10, tzinfo=ZoneInfo("Europe/Berlin"))
        end = start + timedelta(hours=1)
        checker = Mock(side_effect=[True, False])
        self.assertEqual(
            [r.id for r in find_free_rooms(layer, start, end, checker, "south")], ["z"]
        )
        self.assertEqual(checker.call_count, 2)
        checker.assert_any_call(layer, "a", start, end)
        checker.assert_any_call(layer, "z", start, end)

    def test_no_matches_never_calls_checker(self):
        checker = Mock()
        self.assertEqual(find_free_rooms(data(), None, None, checker, "missing"), [])
        checker.assert_not_called()


class FormTests(SimpleTestCase):
    def form(self, values):
        with timezone.override(ZoneInfo("Europe/Berlin")):
            form = FreeRoomSearchForm(values)
            form.is_valid()
            return form

    def test_invalid_or_missing_intervals(self):
        start = "2026-11-22T10:00"
        end = "2026-11-22T11:00"
        for values in [
            {},
            {"start": start},
            {"end": end},
            {"start": "bad", "end": end},
            {"start": start, "end": "bad"},
            {"start": "", "end": end},
            {"start": start, "end": start},
            {"start": end, "end": start},
        ]:
            with self.subTest(values=values):
                self.assertFalse(self.form(values).is_valid())

    def test_berlin_summer_and_winter(self):
        for month, hours in [(1, 1), (7, 2)]:
            with self.subTest(month=month):
                form = self.form(
                    {
                        "start": f"2026-{month:02}-22T10:00",
                        "end": f"2026-{month:02}-22T11:00",
                    }
                )
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(
                    form.cleaned_data["start"].utcoffset(), timedelta(hours=hours)
                )

    def test_rejects_ambiguous_and_nonexistent_local_times(self):
        for start in ["2026-03-29T02:30", "2026-10-25T02:30"]:
            with self.subTest(start=start):
                self.assertIn(
                    "start",
                    self.form({"start": start, "end": start[:10] + "T04:00"}).errors,
                )

    def test_offset_inputs_compared_by_instant(self):
        start = "2026-10-25T02:45+02:00"
        end = "2026-10-25T02:15+01:00"
        self.assertTrue(self.form({"start": start, "end": end}).is_valid())
        self.assertFalse(self.form({"start": end, "end": start}).is_valid())

    def test_historical_and_long_interval_allowed(self):
        self.assertTrue(
            self.form(
                {"start": "2020-01-01T00:00", "end": "2020-01-02T00:00"}
            ).is_valid()
        )


@override_settings(
    ROOT_URLCONF="bookings.tests.urls",
    INSTALLED_APPS=list(dict.fromkeys([*settings.INSTALLED_APPS, "bookings"])),
)
class PageTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())

    def test_login_required_for_both_pages(self):
        self.client.logout()
        for name in ["bookings:index", "bookings:free"]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response.url)

    @patch("bookings.views.get_data_layer")
    def test_search_page_and_shared_base(self, get_data):
        get_data.return_value = data()
        response = self.client.get(reverse("bookings:index"), {"q": " aLp "})
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertEqual([r.id for r in response.context["rooms"]], ["a", "b"])
        self.assertContains(response, "Building South")
        self.assertContains(response, "Capacity 10")
        self.assertNotContains(response, "Zulu")

    @patch("bookings.views.get_data_layer")
    def test_empty_results(self, get_data):
        get_data.return_value = data()
        self.assertContains(
            self.client.get(reverse("bookings:index"), {"q": "missing"}),
            "No rooms match",
        )

    @patch("bookings.views.get_data_layer")
    def test_names_are_escaped(self, get_data):
        layer = data()
        layer.list_rooms.return_value[0].name = "<script>alert(1)</script>"
        get_data.return_value = layer
        response = self.client.get(reverse("bookings:index"))
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    @patch("bookings.views.get_data_layer")
    def test_initial_free_page_does_not_query_data(self, get_data):
        response = self.client.get(reverse("bookings:free"))
        self.assertContains(response, "Find a free room")
        self.assertFalse(response.context["form"].is_bound)
        self.assertIsNone(response.context["rooms"])
        get_data.assert_not_called()

    @patch("bookings.views.get_data_layer")
    def test_invalid_free_search_preserves_inputs_and_never_queries(self, get_data):
        for values in [
            {"search": "1"},
            {"q": "alpha", "start": "bad", "end": "2026-11-22T11:00"},
            {"start": "2026-11-22T10:00", "end": "2026-11-22T10:00"},
        ]:
            with self.subTest(values=values):
                response = self.client.get(reverse("bookings:free"), values)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertIsNone(response.context["rooms"])
                if "q" in values:
                    self.assertEqual(response.context["form"]["q"].value(), "alpha")
        get_data.assert_not_called()

    @patch("bookings.views.get_conflict_checker")
    @patch("bookings.views.get_data_layer")
    def test_free_search_uses_checker_with_aware_times(self, get_data, get_checker):
        get_data.return_value = data()
        checker = Mock(side_effect=[True, False])
        get_checker.return_value = checker
        response = self.client.get(
            reverse("bookings:free"),
            {"q": "south", "start": "2026-11-22T10:00", "end": "2026-11-22T11:00"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([r.id for r in response.context["rooms"]], ["z"])
        self.assertTrue(timezone.is_aware(checker.call_args_list[0].args[2]))
        self.assertEqual(
            checker.call_args_list[0].args[2].utcoffset(), timedelta(hours=1)
        )
        self.assertTemplateUsed(response, "base.html")

    @patch(
        "bookings.views.get_data_layer",
        side_effect=SearchIntegrationPending("internal name"),
    )
    def test_missing_data_shows_unavailable_not_empty_results(self, get_data):
        response = self.client.get(reverse("bookings:index"))
        self.assertContains(response, "temporarily unavailable", status_code=503)
        self.assertNotContains(response, "No rooms match", status_code=503)
        self.assertNotContains(response, "internal name", status_code=503)

    @patch(
        "bookings.views.get_conflict_checker",
        side_effect=SearchIntegrationPending("checker"),
    )
    @patch("bookings.views.get_data_layer")
    def test_missing_checker_never_returns_free_rooms(self, get_data, get_checker):
        get_data.return_value = data()
        response = self.client.get(
            reverse("bookings:free"),
            {"start": "2026-11-22T10:00", "end": "2026-11-22T11:00"},
        )
        self.assertEqual(response.status_code, 503)
        self.assertIsNone(response.context["rooms"])

    def test_post_disallowed(self):
        for name in ["bookings:index", "bookings:free"]:
            with self.subTest(name=name):
                self.assertEqual(self.client.post(reverse(name)).status_code, 405)
