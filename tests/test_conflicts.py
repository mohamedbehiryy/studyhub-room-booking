import json
from datetime import datetime

from app.data import DataLayer
from app.features.conflicts import (
    find_blocked_conflicts,
    find_booking_conflicts,
    find_conflicts,
    overlaps,
)
from app.models import BlockedTime, Booking


def t(hour, minute=0):
    """Helper: a time on Mon 2 Nov 2026, so tests stay short."""
    return datetime(2026, 11, 2, hour, minute)


def test_partial_overlap_clashes():
    # 10-12 and 11-13 share 11-12
    assert overlaps(t(10), t(12), t(11), t(13)) is True


def test_back_to_back_does_not_clash():
    # one ends at 12, the next starts at 12
    assert overlaps(t(10), t(12), t(12), t(14)) is False


def test_inside_another_clashes():
    # 11-12 is fully inside 10-14
    assert overlaps(t(10), t(14), t(11), t(12)) is True


def test_exact_same_time_clashes():
    assert overlaps(t(10), t(12), t(10), t(12)) is True


def test_completely_before_does_not_clash():
    # 8-9 is over before 10-12 starts
    assert overlaps(t(8), t(9), t(10), t(12)) is False


def test_order_does_not_matter():
    # same as the first test, but the bookings swapped
    assert overlaps(t(11), t(13), t(10), t(12)) is True


# --- find_booking_conflicts (R1) ---


def make_data(tmp_path, bookings, blocked_times=()):
    """A DataLayer that reads only the records given here (not data/fake/)."""
    (tmp_path / "bookings.json").write_text(json.dumps(bookings))
    (tmp_path / "blocked_times.json").write_text(json.dumps(list(blocked_times)))
    return DataLayer(source="fake", data_dir=tmp_path)


def booking(id, room_id, start_hour, end_hour, status="active"):
    """Helper: one booking as it would look in bookings.json."""
    return {
        "id": id,
        "room_id": room_id,
        "user_id": "u-1",
        "start": t(start_hour).isoformat(),
        "end": t(end_hour).isoformat(),
        "status": status,
    }


def test_clash_is_found(tmp_path):
    # b-1 (10-12) clashes with 11-13; b-2 (14-15) does not
    data = make_data(tmp_path, [booking("b-1", "r-1", 10, 12), booking("b-2", "r-1", 14, 15)])
    conflicts = find_booking_conflicts(data, "r-1", t(11), t(13))
    assert [b.id for b in conflicts] == ["b-1"]


def test_request_enclosing_a_booking_clashes(tmp_path):
    # the requested 10-14 fully surrounds b-1 (11-12)
    data = make_data(tmp_path, [booking("b-1", "r-1", 11, 12)])
    conflicts = find_booking_conflicts(data, "r-1", t(10), t(14))
    assert [b.id for b in conflicts] == ["b-1"]


def test_back_to_back_is_allowed(tmp_path):
    data = make_data(tmp_path, [booking("b-1", "r-1", 10, 12)])
    assert find_booking_conflicts(data, "r-1", t(12), t(14)) == []  # starts when b-1 ends
    assert find_booking_conflicts(data, "r-1", t(8), t(10)) == []  # ends when b-1 starts


def test_cancelled_booking_is_ignored(tmp_path):
    data = make_data(tmp_path, [booking("b-1", "r-1", 10, 12, status="cancelled")])
    assert find_booking_conflicts(data, "r-1", t(10), t(12)) == []


def test_booking_in_other_room_is_ignored(tmp_path):
    data = make_data(tmp_path, [booking("b-1", "r-2", 10, 12)])
    assert find_booking_conflicts(data, "r-1", t(10), t(12)) == []


def test_exclude_booking_id_skips_only_that_booking(tmp_path):
    data = make_data(tmp_path, [booking("b-1", "r-1", 10, 12), booking("b-2", "r-1", 11, 13)])
    # without exclude both clash; with exclude only b-2 is left
    assert [b.id for b in find_booking_conflicts(data, "r-1", t(10), t(12))] == ["b-1", "b-2"]
    conflicts = find_booking_conflicts(data, "r-1", t(10), t(12), exclude_booking_id="b-1")
    assert [b.id for b in conflicts] == ["b-2"]


def test_empty_room_has_no_conflicts(tmp_path):
    data = make_data(tmp_path, [])
    assert find_booking_conflicts(data, "r-1", t(10), t(12)) == []


# --- find_blocked_conflicts (R2) ---


def blocked(room_id, start_hour, end_hour, reason="maintenance"):
    """Helper: one blocked time as it would look in blocked_times.json."""
    return {
        "room_id": room_id,
        "start": t(start_hour).isoformat(),
        "end": t(end_hour).isoformat(),
        "reason": reason,
    }


def test_blocked_time_clashes(tmp_path):
    # maintenance 10-12 clashes with 11-13
    data = make_data(tmp_path, [], [blocked("r-1", 10, 12)])
    conflicts = find_blocked_conflicts(data, "r-1", t(11), t(13))
    assert [(c.reason, c.start, c.end) for c in conflicts] == [("maintenance", t(10), t(12))]


def test_back_to_back_with_blocked_time_is_allowed(tmp_path):
    data = make_data(tmp_path, [], [blocked("r-1", 10, 12)])
    assert find_blocked_conflicts(data, "r-1", t(12), t(14)) == []  # starts when the block ends
    assert find_blocked_conflicts(data, "r-1", t(8), t(10)) == []  # ends when the block starts


def test_blocked_time_not_overlapping_is_ignored(tmp_path):
    # exam 8-9 in the same room is over before 10-12 starts
    data = make_data(tmp_path, [], [blocked("r-1", 8, 9, reason="exam")])
    assert find_blocked_conflicts(data, "r-1", t(10), t(12)) == []


def test_blocked_time_in_other_room_is_ignored(tmp_path):
    data = make_data(tmp_path, [], [blocked("r-2", 10, 12)])
    assert find_blocked_conflicts(data, "r-1", t(10), t(12)) == []


# --- find_conflicts (R1 + R2 together) ---


def test_find_conflicts_returns_booking_and_blocked_time(tmp_path):
    # booking b-1 (10-11) and an exam (11-12) both fall inside the requested 10-12
    data = make_data(tmp_path, [booking("b-1", "r-1", 10, 11)], [blocked("r-1", 11, 12, reason="exam")])
    conflicts = find_conflicts(data, "r-1", t(10), t(12))
    assert len(conflicts) == 2
    assert isinstance(conflicts[0], Booking) and conflicts[0].id == "b-1"
    assert isinstance(conflicts[1], BlockedTime) and conflicts[1].reason == "exam"


def test_find_conflicts_on_free_room_returns_empty_list(tmp_path):
    # r-1 is free 10-12: everything nearby is back-to-back, cancelled or in another room
    data = make_data(
        tmp_path,
        [booking("b-1", "r-1", 8, 10), booking("b-2", "r-1", 10, 12, status="cancelled")],
        [blocked("r-1", 12, 13), blocked("r-2", 10, 12)],
    )
    assert find_conflicts(data, "r-1", t(10), t(12)) == []
