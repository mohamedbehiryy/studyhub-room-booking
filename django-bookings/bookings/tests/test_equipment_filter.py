from types import SimpleNamespace as Obj

from django.test import SimpleTestCase

from bookings.features.filters import filter_rooms

ROOMS = [
    Obj(id="r1", building="A", capacity=10),
    Obj(id="r2", building="A", capacity=50),
    Obj(id="r3", building="B", capacity=50),
]
EQUIPMENT = {"r1": {"projector"}, "r2": {"projector", "whiteboard"}}


def ids(rooms):
    return [room.id for room in rooms]


class EquipmentFilterTests(SimpleTestCase):
    def run_filter(self, equipment, **kwargs):
        return ids(filter_rooms(ROOMS, equipment=equipment, room_equipment=EQUIPMENT, **kwargs))

    def test_single_equipment(self):
        self.assertEqual(self.run_filter(["Projector"]), ["r1", "r2"])

    def test_several_equipment_must_all_be_present(self):
        self.assertEqual(self.run_filter(["Projector", "Whiteboard"]), ["r2"])

    def test_names_are_trimmed_and_case_insensitive(self):
        self.assertEqual(self.run_filter(["  PROJECTOR "]), ["r1", "r2"])

    def test_no_equipment_means_no_restriction(self):
        for equipment in [None, [], ["", "  "]]:
            with self.subTest(equipment=equipment):
                self.assertEqual(self.run_filter(equipment), ["r1", "r2", "r3"])

    def test_room_without_equipment_data_is_excluded(self):
        self.assertNotIn("r3", self.run_filter(["Projector"]))

    def test_unknown_equipment_matches_nothing(self):
        self.assertEqual(self.run_filter(["Hologram"]), [])

    def test_missing_equipment_map_matches_nothing(self):
        self.assertEqual(ids(filter_rooms(ROOMS, equipment=["Projector"])), [])

    def test_combined_with_capacity_and_building(self):
        self.assertEqual(self.run_filter(["Projector"], min_capacity=20), ["r2"])
        self.assertEqual(self.run_filter(["Projector"], building="B"), [])
