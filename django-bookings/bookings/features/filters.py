"""R9/R10/S2-07 filters: minimum capacity, building and equipment."""


def filter_rooms(rooms, min_capacity=None, building="", equipment=(), room_equipment=None):
    """Keep rooms matching every given filter (AND); keep the input order.

    - min_capacity: capacity >= N; None or 0 means no restriction.
    - building: trimmed, case-insensitive exact match; blank means no restriction.
    - equipment: names; a room must have all of them (trimmed, case-insensitive).
    - room_equipment: map room ID -> set of casefolded equipment names.
    """
    result = list(rooms)

    if min_capacity:
        result = [room for room in result if room.capacity >= min_capacity]

    wanted_building = (building or "").strip().casefold()
    if wanted_building:
        result = [
            room for room in result if room.building.casefold() == wanted_building
        ]

    wanted_equipment = {
        name.strip().casefold() for name in (equipment or ()) if name and name.strip()
    }
    if wanted_equipment:
        available = room_equipment or {}
        result = [
            room
            for room in result
            if wanted_equipment <= set(available.get(room.id, ()))
        ]

    return result
