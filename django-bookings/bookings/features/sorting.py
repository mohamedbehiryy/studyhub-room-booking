"""S2-08 (R11): room sorting."""


def sort_rooms(rooms, sort="name"):
    """Return a new sorted list; the input is not changed.

    - "capacity": largest first, ties by name, then ID.
    - "name" (default) or any unknown value: by name, then ID.
    """
    if sort == "capacity":
        return sorted(
            rooms, key=lambda room: (-room.capacity, room.name.casefold(), room.id)
        )
    return sorted(rooms, key=lambda room: (room.name.casefold(), room.id))
