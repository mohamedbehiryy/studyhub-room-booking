"""S2-07: equipment lookup against Team 4's rooms models."""

import unittest

from django.apps import apps

if not apps.is_installed("rooms"):
    raise unittest.SkipTest("Run with --settings=rooms.test_settings to test the equipment lookup.")

from django.test import TestCase

from bookings.features.equipment import equipment_choices, get_room_equipment
from rooms.models import Building, Equipment, Room, RoomEquipment


class EquipmentLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        building = Building.objects.create(building_id="B1", code="A", name="Building A")
        for room_id, name in [("R001", "A001"), ("R002", "A002")]:
            Room.objects.create(room_id=room_id, room_name=name, building=building, capacity=30, bookable=True)
        items = {
            name: Equipment.objects.create(equipment_id=f"E{i}", equipment_name=name)
            for i, name in enumerate(["Projector", "Whiteboard", "Camera", "Printer"], start=1)
        }
        for i, (name, quantity, condition) in enumerate(
            [
                ("Projector", 1, "Good"),
                ("Whiteboard", 2, "Good"),
                ("Camera", 1, "Missing"),
                ("Printer", 0, "Good"),
            ],
            start=1,
        ):
            RoomEquipment.objects.create(
                room_equipment_id=f"RE{i}",
                room_id="R001",
                equipment=items[name],
                quantity=quantity,
                available_quantity=quantity,
                condition=condition,
            )

    def test_only_present_and_working_equipment_counts(self):
        self.assertEqual(
            get_room_equipment(["R001", "R002"]),
            {"R001": {"projector", "whiteboard"}},
        )

    def test_only_requested_rooms_are_returned(self):
        self.assertEqual(get_room_equipment(["R002"]), {})

    def test_choices_list_all_equipment_sorted(self):
        self.assertEqual(
            [name for name, _ in equipment_choices()],
            ["Camera", "Printer", "Projector", "Whiteboard"],
        )
