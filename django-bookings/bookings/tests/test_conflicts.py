"""R1/R2 conflict check, moved from the prototype's tests/test_conflicts.py.

Uses an in-memory fake data layer, so no database or JSON file is read.
"""

import uuid
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from bookings.dependencies import get_conflict_checker
from bookings.features.conflicts import (
    find_blocked_conflicts,
    find_booking_conflicts,
    find_conflicts,
    overlaps,
)

BERLIN = ZoneInfo("Europe/Berlin")


def t(hour, minute=0):
    """Helper: a Berlin time on Mon 2 Nov 2026, so tests stay short."""
    return datetime(2026, 11, 2, hour, minute, tzinfo=BERLIN)


def booking(id, room_id, start_hour, end_hour, status="active"):
    return SimpleNamespace(
        id=id, room_id=room_id, start=t(start_hour), end=t(end_hour), status=status
    )


def blocked(room_id, start_hour, end_hour, reason="maintenance"):
    return SimpleNamespace(room_id=room_id, start=t(start_hour), end=t(end_hour), reason=reason)


class FakeData:
    """Returns only the records given here, with the prototype's data-layer
    signatures (requirements.md, R0)."""

    def __init__(self, bookings=(), blocked_times=()):
        self.bookings = list(bookings)
        self.blocked_times = list(blocked_times)

    def list_bookings(self, room_id=None, user_id=None):
        return [
            b
            for b in self.bookings
            if (room_id is None or b.room_id == room_id) and (user_id is None or b.user_id == user_id)
        ]

    def list_blocked_times(self):
        # Every room's blocked times: the checker filters by room itself.
        return list(self.blocked_times)


class OverlapTests(SimpleTestCase):
    def test_partial_overlap_clashes(self):
        # 10-12 and 11-13 share 11-12
        self.assertIs(overlaps(t(10), t(12), t(11), t(13)), True)

    def test_back_to_back_does_not_clash(self):
        # one ends at 12, the next starts at 12
        self.assertIs(overlaps(t(10), t(12), t(12), t(14)), False)

    def test_inside_another_clashes(self):
        # 11-12 is fully inside 10-14
        self.assertIs(overlaps(t(10), t(14), t(11), t(12)), True)

    def test_exact_same_time_clashes(self):
        self.assertIs(overlaps(t(10), t(12), t(10), t(12)), True)

    def test_completely_before_does_not_clash(self):
        # 8-9 is over before 10-12 starts
        self.assertIs(overlaps(t(8), t(9), t(10), t(12)), False)

    def test_order_does_not_matter(self):
        # same as the first test, but the ranges swapped
        self.assertIs(overlaps(t(11), t(13), t(10), t(12)), True)


class BookingConflictTests(SimpleTestCase):
    """find_booking_conflicts (R1)."""

    def test_clash_is_found(self):
        # b-1 (10-12) clashes with 11-13; b-2 (14-15) does not
        data = FakeData([booking("b-1", "R001", 10, 12), booking("b-2", "R001", 14, 15)])
        conflicts = find_booking_conflicts(data, "R001", t(11), t(13))
        self.assertEqual([b.id for b in conflicts], ["b-1"])

    def test_request_enclosing_a_booking_clashes(self):
        # the requested 10-14 fully surrounds b-1 (11-12)
        data = FakeData([booking("b-1", "R001", 11, 12)])
        conflicts = find_booking_conflicts(data, "R001", t(10), t(14))
        self.assertEqual([b.id for b in conflicts], ["b-1"])

    def test_back_to_back_is_allowed(self):
        data = FakeData([booking("b-1", "R001", 10, 12)])
        self.assertEqual(find_booking_conflicts(data, "R001", t(12), t(14)), [])  # starts when b-1 ends
        self.assertEqual(find_booking_conflicts(data, "R001", t(8), t(10)), [])  # ends when b-1 starts

    def test_cancelled_booking_is_ignored(self):
        data = FakeData([booking("b-1", "R001", 10, 12, status="cancelled")])
        self.assertEqual(find_booking_conflicts(data, "R001", t(10), t(12)), [])

    def test_booking_in_other_room_is_ignored(self):
        data = FakeData([booking("b-1", "R002", 10, 12)])
        self.assertEqual(find_booking_conflicts(data, "R001", t(10), t(12)), [])

    def test_other_rooms_are_ignored_even_if_the_data_layer_returns_them(self):
        class IgnoresRoomData(FakeData):
            def list_bookings(self, room_id=None, user_id=None):
                return list(self.bookings)  # every room's bookings

        data = IgnoresRoomData([booking("b-1", "R002", 10, 12), booking("b-2", "R001", 11, 13)])
        conflicts = find_booking_conflicts(data, "R001", t(10), t(12))
        self.assertEqual([b.id for b in conflicts], ["b-2"])
        self.assertEqual([c.id for c in find_conflicts(data, "R003", t(10), t(12))], [])

    def test_exclude_booking_id_skips_only_that_booking(self):
        data = FakeData([booking("b-1", "R001", 10, 12), booking("b-2", "R001", 11, 13)])
        # without exclude both clash; with exclude only b-2 is left
        self.assertEqual(
            [b.id for b in find_booking_conflicts(data, "R001", t(10), t(12))], ["b-1", "b-2"]
        )
        conflicts = find_booking_conflicts(data, "R001", t(10), t(12), exclude_booking_id="b-1")
        self.assertEqual([b.id for b in conflicts], ["b-2"])

    def test_exclude_matches_a_uuid_given_as_text(self):
        booking_id = uuid.uuid4()
        data = FakeData([booking(booking_id, "R001", 10, 12)])
        self.assertEqual(
            find_booking_conflicts(data, "R001", t(10), t(12), exclude_booking_id=str(booking_id)),
            [],
        )

    def test_empty_room_has_no_conflicts(self):
        self.assertEqual(find_booking_conflicts(FakeData(), "R001", t(10), t(12)), [])


class BlockedConflictTests(SimpleTestCase):
    """find_blocked_conflicts (R2)."""

    def test_blocked_time_clashes(self):
        # maintenance 10-12 clashes with 11-13
        data = FakeData(blocked_times=[blocked("R001", 10, 12)])
        conflicts = find_blocked_conflicts(data, "R001", t(11), t(13))
        self.assertEqual(
            [(c.reason, c.start, c.end) for c in conflicts], [("maintenance", t(10), t(12))]
        )

    def test_back_to_back_with_blocked_time_is_allowed(self):
        data = FakeData(blocked_times=[blocked("R001", 10, 12)])
        self.assertEqual(find_blocked_conflicts(data, "R001", t(12), t(14)), [])  # starts when the block ends
        self.assertEqual(find_blocked_conflicts(data, "R001", t(8), t(10)), [])  # ends when the block starts

    def test_blocked_time_not_overlapping_is_ignored(self):
        # exam 8-9 in the same room is over before 10-12 starts
        data = FakeData(blocked_times=[blocked("R001", 8, 9, reason="exam")])
        self.assertEqual(find_blocked_conflicts(data, "R001", t(10), t(12)), [])

    def test_blocked_time_in_other_room_is_ignored(self):
        data = FakeData(blocked_times=[blocked("R002", 10, 12)])
        self.assertEqual(find_blocked_conflicts(data, "R001", t(10), t(12)), [])


class FindConflictsTests(SimpleTestCase):
    """find_conflicts (R1 + R2 together)."""

    def test_returns_booking_and_blocked_time(self):
        # booking b-1 (10-11) and an exam (11-12) both fall inside the requested 10-12
        data = FakeData([booking("b-1", "R001", 10, 11)], [blocked("R001", 11, 12, reason="exam")])
        conflicts = find_conflicts(data, "R001", t(10), t(12))
        self.assertEqual(len(conflicts), 2)
        self.assertEqual(conflicts[0].id, "b-1")
        self.assertEqual(conflicts[1].reason, "exam")
        self.assertTrue(conflicts)

    def test_free_room_returns_empty_list(self):
        # R001 is free 10-12: everything nearby is back-to-back, cancelled or in another room
        data = FakeData(
            [booking("b-1", "R001", 8, 10), booking("b-2", "R001", 10, 12, status="cancelled")],
            [blocked("R001", 12, 13), blocked("R002", 10, 12)],
        )
        result = find_conflicts(data, "R001", t(10), t(12))
        self.assertEqual(result, [])
        self.assertFalse(result)

    def test_times_in_other_time_zones_are_compared_by_instant(self):
        # 10:00-12:00 Berlin (CET, UTC+1) is 09:00-11:00 UTC
        data = FakeData([booking("b-1", "R001", 10, 12)])
        utc = dt_timezone.utc
        self.assertTrue(
            find_conflicts(
                data, "R001", datetime(2026, 11, 2, 10, 59, tzinfo=utc), datetime(2026, 11, 2, 12, tzinfo=utc)
            )
        )
        self.assertFalse(
            find_conflicts(
                data, "R001", datetime(2026, 11, 2, 11, tzinfo=utc), datetime(2026, 11, 2, 12, tzinfo=utc)
            )
        )

    def test_naive_times_are_rejected(self):
        naive = datetime(2026, 11, 2, 10)
        data = FakeData()
        for start, end in [(naive, t(12)), (t(10), naive.replace(hour=12)), (naive, naive.replace(hour=12))]:
            with self.subTest(start=start, end=end):
                with self.assertRaises(ValueError):
                    find_conflicts(data, "R001", start, end)

    def test_end_not_after_start_is_rejected(self):
        for start, end in [(t(12), t(10)), (t(10), t(10))]:
            with self.subTest(start=start, end=end):
                with self.assertRaises(ValueError):
                    find_conflicts(FakeData(), "R001", start, end)

    def test_search_gets_this_checker(self):
        self.assertIs(get_conflict_checker(), find_conflicts)
