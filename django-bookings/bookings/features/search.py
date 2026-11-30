"""R7/R8 search, independent of HTTP and of the storage implementation.

The data-layer room contract retains id/name/building/capacity/bookable attributes.
Mohamed's adapter maps Team 4 room_id/room_name/building to this contract.
"""


def search_rooms(data, q=""):
    """Return bookable name/building matches, sorted by name then ID, without mutation."""
    needle = q.strip().casefold()
    rooms = [
        room
        for room in data.list_rooms()
        if room.bookable
        and (
            not needle
            or needle in room.name.casefold()
            or needle in room.building.casefold()
        )
    ]
    return sorted(rooms, key=lambda room: (room.name.casefold(), room.id))


def find_free_rooms(data, start, end, conflict_checker, q=""):
    """Use the shared checker; no second overlap algorithm lives in search."""
    return [
        room
        for room in search_rooms(data, q)
        if not conflict_checker(data, room.id, start, end)
    ]
