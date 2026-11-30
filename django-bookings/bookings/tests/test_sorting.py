from types import SimpleNamespace as Obj

from django.test import SimpleTestCase

from bookings.features.sorting import sort_rooms


def rooms():
    return [
        Obj(id="z1", name="Zulu", capacity=50),
        Obj(id="b1", name="Beta", capacity=20),
        Obj(id="a2", name="alpha", capacity=20),
        Obj(id="a1", name="Alpha", capacity=20),
        Obj(id="s1", name="Small", capacity=5),
    ]


def ids(items):
    return [room.id for room in items]


class SortRoomsTests(SimpleTestCase):
    def test_name_is_the_default(self):
        self.assertEqual(ids(sort_rooms(rooms())), ["a1", "a2", "b1", "s1", "z1"])

    def test_name_order_ignores_case_and_breaks_ties_by_id(self):
        self.assertEqual(ids(sort_rooms(rooms(), "name")), ["a1", "a2", "b1", "s1", "z1"])

    def test_capacity_is_largest_first(self):
        self.assertEqual(ids(sort_rooms(rooms(), "capacity"))[0], "z1")
        self.assertEqual(ids(sort_rooms(rooms(), "capacity"))[-1], "s1")

    def test_capacity_ties_are_sorted_by_name_then_id(self):
        # 20 seats: Alpha(a1), alpha(a2) share a name, then Beta
        self.assertEqual(ids(sort_rooms(rooms(), "capacity")), ["z1", "a1", "a2", "b1", "s1"])

    def test_unknown_or_empty_value_falls_back_to_name(self):
        for value in ["price", "CAPACITY", "", None]:
            with self.subTest(sort=value):
                self.assertEqual(ids(sort_rooms(rooms(), value)), ["a1", "a2", "b1", "s1", "z1"])

    def test_input_is_not_changed(self):
        original = rooms()
        before = ids(original)
        sort_rooms(original, "capacity")
        self.assertEqual(ids(original), before)

    def test_empty_list(self):
        self.assertEqual(sort_rooms([], "capacity"), [])
