# S2-02: point Booking.room to Team 4's rooms.Room and remove the stand-in Room model.

import django.db.models.deletion
from django.db import migrations, models


def copy_standin_rooms_to_team4(apps, schema_editor):
    """Copy any stand-in rooms missing from rooms.Room so existing bookings stay valid."""
    StandInRoom = apps.get_model("bookings", "Room")
    Team4Room = apps.get_model("rooms", "Room")
    Building = apps.get_model("rooms", "Building")

    existing_room_ids = set(Team4Room.objects.values_list("room_id", flat=True))
    buildings_by_code = {b.code: b for b in Building.objects.all()}
    used_building_ids = {b.building_id for b in buildings_by_code.values()}

    def get_or_create_building(code):
        building = buildings_by_code.get(code)
        if building is not None:
            return building
        idx = 1
        while f"MIG{idx:03d}" in used_building_ids:
            idx += 1
        candidate = f"MIG{idx:03d}"
        building = Building.objects.create(
            building_id=candidate,
            code=code,
            name=f"Building {code}",
        )
        buildings_by_code[code] = building
        used_building_ids.add(candidate)
        return building

    for standin in StandInRoom.objects.all().order_by("room_id"):
        if standin.room_id in existing_room_ids:
            continue
        building = get_or_create_building(standin.building)
        Team4Room.objects.create(
            room_id=standin.room_id,
            room_name=standin.room_name,
            building=building,
            capacity=standin.capacity,
            bookable=standin.bookable,
        )
        existing_room_ids.add(standin.room_id)


def copy_booked_rooms_to_standin(apps, schema_editor):
    """Reverse helper: recreate stand-in rooms for existing bookings before reverting FK."""
    StandInRoom = apps.get_model("bookings", "Room")
    Team4Room = apps.get_model("rooms", "Room")
    Booking = apps.get_model("bookings", "Booking")

    booked_ids = set(Booking.objects.values_list("room_id", flat=True))
    for room in Team4Room.objects.select_related("building").filter(room_id__in=booked_ids):
        StandInRoom.objects.update_or_create(
            room_id=room.room_id,
            defaults={
                "room_name": room.room_name,
                "building": room.building.code,
                "capacity": room.capacity,
                "bookable": room.bookable,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("bookings", "0001_initial"),
        ("rooms", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            copy_standin_rooms_to_team4,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="booking",
            name="room",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bookings",
                to="rooms.room",
            ),
        ),
        migrations.RunPython(
            migrations.RunPython.noop,
            reverse_code=copy_booked_rooms_to_standin,
        ),
        migrations.DeleteModel(
            name="Room",
        ),
    ]
