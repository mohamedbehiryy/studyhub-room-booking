"""Room filters (R9, R10): minimum capacity, building and equipment."""

from typing import Iterable, List, Optional, Set, Union

from app.models import Room


def _clean_equipment(equipment: Union[str, Iterable[str], None]) -> Set[str]:
    """Turn the equipment filter into a set of trimmed, casefolded, non-empty items."""
    if equipment is None:
        return set()
    items = equipment.split(",") if isinstance(equipment, str) else equipment
    cleaned = {item.strip().casefold() for item in items}
    cleaned.discard("")
    return cleaned


def filter_rooms(
    rooms: List[Room],
    min_capacity: Optional[int] = None,
    building: Optional[str] = None,
    equipment: Union[str, List[str], None] = None,
) -> List[Room]:
    """Keep only the rooms that match every filter that is given (AND).

    - min_capacity: capacity >= N. None means no restriction (0 means no minimum).
    - building: trimmed, case-insensitive exact match.
    - equipment: a list, or a comma-separated string. Items are trimmed and
      empty items are dropped. The room must have ALL items.
    Empty filters are ignored. The input list is never changed.
    """
    result = list(rooms)

    if min_capacity is not None:
        result = [room for room in result if room.capacity >= min_capacity]

    if building is not None:
        wanted_building = building.strip().casefold()
        if wanted_building:
            result = [
                room for room in result if room.building.casefold() == wanted_building
            ]

    wanted_equipment = _clean_equipment(equipment)
    if wanted_equipment:
        result = [
            room
            for room in result
            if wanted_equipment <= {item.casefold() for item in room.equipment}
        ]

    return result
