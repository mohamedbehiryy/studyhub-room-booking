<!-- Bookings section of the shared StudyHub docs/interfaces.md (Team 1), copied as of 30 Nov 2026. Other teams' sections are not included. -->

## Bookings: Team 1 ↔ Teams 2, 3, 4 and 6

**Owner:** Team 1 (Behiry; Robin for the Booking model, Mohamed for the data layer) · **Users:** Team 2, Team 3, Team 4, Team 6
**Proposed:** Fri 20 Nov 2026 · **OKs wanted by:** Mon 23 Nov 2026 (Scrum of Scrums)
**Sign-off:** Team 1 ✔ · Team 2 ☐ · Team 3 ☐ · Team 4 ☐ · Team 6 ☐
**Code:** `web/bookings/services.py` · **Tests:** `web/bookings/tests/test_services.py`

### How it is called

We are one Django project, so this is a **Python function call**, not HTTP. Import only from
`bookings.services`:

```python
from bookings.services import check_booking, create_booking, BookingError
```

**Stored with the Booking model (S1-02).** Rooms are Team 1's stand-in Room until Team 4's Room is in
`main` (S2-02). There are no blocked times yet: they come with Team 4's BlockedTime model. The conflict
check reads through the data layer (Mohamed, S1-04, `get_data_layer()`). Signatures, return values and
errors stay the same when Team 4's models arrive.

Marked **proposed**: depends on the Booking model or the data layer, or is still waiting for a
team's confirmation.

### Booking data

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | Stable, never reused. *Proposed* until the Booking model is merged |
| `room_id` | string | Foreign key to Team 4's `rooms.Room`, whose primary key is `room_id` (`R001` … `R147`), so the booking stores that value. *Proposed* until Team 4's Room model is in `main` |
| `user` | `accounts.User` (UUID) | Team 5's user. Other modules get `user_id` only |
| `start`, `end` | timezone-aware datetime | Half-open `[start, end)`: a booking ending 10:00 and one starting 10:00 don't overlap. Shown in Europe/Berlin |
| `status` | `"active"` or `"cancelled"` | |
| `title` | string, may be empty | |
| `created_at`, `cancelled_at` | timezone-aware datetime | `cancelled_at` is `None` while active |
| `updated_at` | timezone-aware datetime | Time of the last change, for example a cancel. Kept by Team 1; not in the records other modules get |

- Cancelling **never deletes** a booking; it sets `status="cancelled"` and `cancelled_at`.
- The `user` link is `PROTECT`: an account with bookings can't be deleted until Team 1's bookings privacy adapter has handled them (S2-06, Fri 27 Nov).
- Callers get read-only records (`BookingRecord`, `Conflict`, `BookingStatistic`), never the model.

### Booking rules (applied by `check_booking` and `create_booking`)

Policy approved by Team 1's Product Owner, 29 Oct 2026:

| Rule | Error (`code`) |
|---|---|
| A logged-in user is required | `NotAllowed` (`not_allowed`) |
| Times are timezone-aware and `end > start` | `InvalidTimes` (`invalid_times`) |
| The room exists | `RoomNotFound` (`room_not_found`) |
| The room is bookable | `RoomNotBookable` (`room_not_bookable`) |
| The start is not in the past | `StartInPast` (`start_in_past`) |
| At most 2 hours (exactly 2 hours is allowed) | `BookingTooLong` (`too_long`) |
| No overlap with an active booking or a blocked time | `BookingConflict` (`conflict`) |
| At most 3 active upcoming bookings per user (R6); bookings that are over don't count | `TooManyActiveBookings` (`too_many_bookings`) |

All errors are subclasses of `BookingError`. Each has a `code` for your logic and a message you can
show the student (`str(error)`). They are checked in the order above.

The **user is always passed server-side** as an `accounts.User` object (for example `request.user`),
never taken from a form, URL or request body.

### Team 2 – Study Groups

**Is the room free?**

```python
check_booking(user, room_id: str, start: datetime, end: datetime) -> None
```

Returns `None` if `create_booking` with the same values would succeed right now. Otherwise raises
the `BookingError` it would raise. Nothing is saved.

**Create a booking**

```python
create_booking(user, room_id: str, start: datetime, end: datetime, title: str = "") -> BookingRecord
```

Applies every rule above and saves an active booking for `user` (for a group session: the member
who books). The check and the save run in one transaction, so two callers can't both get the same
slot: the room is locked while the check and the save run.

**What is in the way?** (also used by Team 1's free-room search)

```python
find_conflicts(room_id: str, start: datetime, end: datetime,
               exclude_booking_id: UUID | None = None) -> list[Conflict]
```

`Conflict(kind, start, end)`, `kind` is `"booking"` or `"blocked"`. No user data. An empty list
means the room is free; booking rules are not applied. Errors: `InvalidTimes`, `RoomNotFound`.

### Team 3 – Calendar & Notifications

Team 1 calls Team 3: after every booking is **created or cancelled** (including cancellations caused
by a room block), we call Team 3's `record_booking_after_commit(...)`. The format, guarantees and
the logging stub are in Team 3's section **"Notifications: Team 3 ↔ Teams 1 and 2"** in this file
(Team 3's MR !6) and not repeated here. Team 1 builds the call by Fri 27 Nov (S2-04).

### Team 4 – Room Administration: admin blocks a booked room (*proposed*)

*Proposed to Team 4 on 18 Nov, not yet confirmed by Team 4 or by Mohamed (S1-14).* Both
functions only affect **future** bookings: active bookings in the room that start after now and
overlap `[start, end)`. Past, already started, adjacent and cancelled bookings never change.

```python
list_bookings_in_window(room_id: str, start: datetime, end: datetime) -> list[BookingRecord]
```

For the warning before the admin confirms. Sorted by start. Errors: `InvalidTimes`, `RoomNotFound`.

```python
cancel_bookings_in_window(room_id: str, start: datetime, end: datetime,
                          reason: str, cancelled_by) -> list[BookingRecord]
```

Cancels exactly those bookings and returns them as cancelled. `cancelled_by` is the admin's
`accounts.User` and needs `accounts.access_room_administration` (Room Administrators), else
`NotAllowed`. `reason` (e.g. "Maintenance") is passed on to Team 3 if they accept it. Call it inside
the same transaction that saves the block (S2-09); Team 3 is told after that transaction commits.

### Team 6 – Analytics (read-only)

```python
list_bookings_for_statistics(start: datetime, end: datetime) -> list[BookingStatistic]
```

Every booking, active or cancelled, that overlaps `[start, end)`, sorted by start.
`BookingStatistic` has exactly `id`, `room_id`, `start`, `end`, `status`, `created_at` and
`cancelled_at`: **no user, no title, no names or emails**. Errors: `InvalidTimes`.

### Open points

- Team 2: do you also need to cancel a session's booking? Tell us and we add a function.
- Team 4 and Mohamed: confirm the two admin-block functions (S1-14).
- Team 6: confirm the fields above are what your statistics need (S2-10).

### Checks (how we know it works)

- `web/bookings/tests/test_services.py` (every error, overlap and back-to-back, the 3-booking limit,
  admin-block window, no personal data for Team 6), run against the Booking model.
- First integration test with Team 4 on Wed 25 Nov (S2-03); Team 2's session flow by Mon 30 Nov (S2-05).
