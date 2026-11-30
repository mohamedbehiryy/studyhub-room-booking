from types import SimpleNamespace as Obj
from unittest.mock import Mock

from django.test import SimpleTestCase

from bookings.features.filters import filter_rooms
from bookings.features.search import search_rooms
from bookings.forms import RoomFilterForm


def data():
    rooms = [
        Obj(id=i, name=n, building=b, capacity=c, bookable=ok)
        for i, n, b, c, ok in [
            ("z", "Zulu", "South", 20, True),
            ("b", "alpha", "North", 8, True),
            ("a", "ALPHA", "South", 6, True),
            ("s", "Straße", "East", 12, True),
            ("n", "Beta", "North Annex", 30, True),
            ("x", "Closed", "North", 40, False),
        ]
    ]
    return Obj(list_rooms=Mock(return_value=rooms))


def ids(rooms):
    return [room.id for room in rooms]


class FilterRoomsTests(SimpleTestCase):
    def rooms(self):
        return search_rooms(data())  # bookable only, sorted: a, b, n, s, z

    def test_capacity_equal_greater_and_lower(self):
        for minimum, expected in [
            (12, ["n", "s", "z"]),  # equal capacity is kept
            (13, ["n", "z"]),
            (31, []),
            (6, ["a", "b", "n", "s", "z"]),
        ]:
            with self.subTest(min_capacity=minimum):
                self.assertEqual(ids(filter_rooms(self.rooms(), minimum)), expected)

    def test_missing_and_zero_capacity_apply_no_restriction(self):
        for minimum in [None, 0]:
            with self.subTest(min_capacity=minimum):
                self.assertEqual(
                    ids(filter_rooms(self.rooms(), minimum)),
                    ["a", "b", "n", "s", "z"],
                )

    def test_building_is_trimmed_case_insensitive_exact_match(self):
        for building, expected in [
            (" nOrTh ", ["b"]),  # not "North Annex"
            ("south", ["a", "z"]),
            ("nor", []),  # no substring match
            ("", ["a", "b", "n", "s", "z"]),
            ("   ", ["a", "b", "n", "s", "z"]),
            (None, ["a", "b", "n", "s", "z"]),
        ]:
            with self.subTest(building=building):
                self.assertEqual(
                    ids(filter_rooms(self.rooms(), building=building)), expected
                )

    def test_filters_combine_with_search_using_and(self):
        layer = data()
        for q, minimum, building, expected in [
            ("south", 10, "", ["z"]),
            ("south", None, " SOUTH ", ["a", "z"]),
            ("north", 10, "", ["n"]),
            ("north", 10, "north", []),
            ("north", None, "north annex", ["n"]),
            ("alpha", 7, " north ", ["b"]),
            ("alpha", 7, "south", []),
            ("", 0, "", ["a", "b", "n", "s", "z"]),
        ]:
            with self.subTest(q=q, min_capacity=minimum, building=building):
                found = filter_rooms(search_rooms(layer, q), minimum, building)
                self.assertEqual(ids(found), expected)

    def test_closed_rooms_stay_excluded(self):
        # Room "x" has capacity 40 but is not bookable.
        found = filter_rooms(search_rooms(data()), 40)
        self.assertEqual(ids(found), [])

    def test_order_is_preserved_and_input_is_not_changed(self):
        rooms = self.rooms()
        before = list(rooms)
        found = filter_rooms(rooms, 10, "")
        self.assertEqual(ids(found), ["n", "s", "z"])
        self.assertEqual(rooms, before)
        self.assertIsNot(found, rooms)


class RoomFilterFormTests(SimpleTestCase):
    def test_empty_values_are_valid_and_ignored(self):
        for values in [{}, {"min_capacity": "", "building": ""}, {"min_capacity": "  "}]:
            with self.subTest(values=values):
                form = RoomFilterForm(values)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertIsNone(form.cleaned_data["min_capacity"])
                self.assertEqual(form.cleaned_data["building"], "")

    def test_values_are_trimmed(self):
        form = RoomFilterForm(
            {"q": " alp ", "min_capacity": " 30 ", "building": " ITC2 "}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["min_capacity"], 30)
        self.assertEqual(form.cleaned_data["building"], "ITC2")

    def test_zero_capacity_is_valid(self):
        form = RoomFilterForm({"min_capacity": "0"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["min_capacity"], 0)

    def test_negative_or_non_integer_capacity_is_invalid(self):
        for value in ["-5", "abc", "1.5", "10x"]:
            with self.subTest(min_capacity=value):
                form = RoomFilterForm({"min_capacity": value})
                self.assertFalse(form.is_valid())
                self.assertIn("min_capacity", form.errors)
