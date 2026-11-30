"""S2-07: equipment data from Team 4's rooms app (room ID is the shared key)."""

from django.apps import apps

# Equipment only counts if it is in the room and works.
USABLE_CONDITIONS = ("Good",)


def equipment_choices():
    """(name, name) pairs for the filter form; empty if Team 4's app is not installed."""
    if not apps.is_installed("rooms"):
        return []
    from rooms.models import Equipment

    names = Equipment.objects.order_by("equipment_name").values_list("equipment_name", flat=True)
    return [(name, name) for name in names]


def get_room_equipment(room_ids):
    """Map room ID -> set of casefolded equipment names that are present and usable."""
    if not apps.is_installed("rooms"):
        return {}
    from rooms.models import RoomEquipment

    rows = RoomEquipment.objects.filter(
        room_id__in=list(room_ids),
        quantity__gte=1,
        condition__in=USABLE_CONDITIONS,
    ).values_list("room_id", "equipment__equipment_name")
    result = {}
    for room_id, name in rows:
        result.setdefault(room_id, set()).add(name.casefold())
    return result
