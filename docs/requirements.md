# Room booking requirements

Product owner: Hawary. Baseline: Team 1 project plan dated 27 October 2026.
Policy values approved by Hawary on 29 October 2026.

This Markdown document is the source of truth for requirements and acceptance
criteria. GitLab issues track ownership and progress and reference this document;
there is no separate JSON requirements file. `app/rules.py` holds the executable
policy constants. The shared services specified below have named implementation
owners; GitLab issues and merge requests track their delivery.

## Shared acceptance rules

- Times follow `app.models.TimeRange`: Berlin local datetimes without a timezone;
  end must be strictly after start. Timezone-bearing inputs are rejected rather
  than silently converted. The existing model contract is unchanged.
- Intervals are half-open: `[start, end)`. Overlap means
  `existing.start < requested.end and requested.start < existing.end`.
  Adjacent intervals are allowed.
- Features use the shared data layer. They do not open fake-data files themselves.
- Each owner supplies tests for their requirement. A requirement is complete only
  when its acceptance checks pass and its implementation is merged.
- Must requirements take priority over Should and Could. R15 (recurrence, waiting
  lists and email notifications) is out of scope; Team 3 handles reminders.
- Policy constants are defined in `app/rules.py`. Optional limits are implemented
  only with their corresponding requirement; importing a constant does not enable it.

### Shared dependencies and ownership

| Dependency | Owner | Due | Contract / consumers |
| --- | --- | --- | --- |
| Data layer, `app/data/` (R0) | Mohamed | 2026-11-02 | All features; required before R1/R2 on 9 November |
| Fake login, `app/auth.py` | Behiry | 2026-11-02 | `get_current_user()` for booking and cancellation |
| Berlin clock, `app/clock.py` | Behiry | 2026-11-02 | `now()` for R5, R6, R12, R13 and R14 |

**Fake login:** `get_current_user()` is a shared FastAPI dependency that reads
`X-User-Id`, looks up that ID through R0's data layer and returns an
`app.models.User`. A missing, empty or unknown ID returns **401**, not 404/422.
The user ID and role come from that lookup, never from a request-body user/role
field. `POST /bookings`, `GET /bookings/me` and
`POST /bookings/{id}/cancel` all use `Depends(get_current_user)`; the room-search
and availability GET endpoints do not require login in the fake-data version.
Tests override `app.dependency_overrides[get_current_user]` and clear overrides
after each test. Behiry supplies tests for a known student, known admin, and
missing/empty/unknown headers. This header is a development stub; when Team 5
delivers login, replace the dependency while preserving its returned `User`
contract. Team 4 supplies room data, not authentication.

**Clock:** `app.clock.now() -> datetime` returns current **Berlin local time with
no timezone**, matching the existing models. Obtain it with
`datetime.now(ZoneInfo("Europe/Berlin")).replace(tzinfo=None)` rather than the
host machine's default timezone. Endpoint handlers use `Depends(now)` and pass
that single request-time value to business functions; R5/R6 checks in one booking
request therefore use the same instant. Features must not call `datetime.now()`
independently. Tests override `app.dependency_overrides[now]` with a fixed naive
Berlin datetime, pass that value to unit-tested business functions, and clear
overrides afterward. Behiry supplies tests for Berlin winter/summer offsets and
the override; feature owners test their time boundaries with the injected value.

### Standard HTTP errors

| Status | Meaning | Cases |
| --- | --- | --- |
| 401 | User not authenticated | Missing, empty or unknown `X-User-Id` on a protected endpoint |
| 403 | Action not allowed | Student cancelling another user's booking; room marked non-bookable; cancellation deadline missed when R14 is enabled |
| 404 | Resource not found | Unknown room or booking ID (an unknown authentication user is 401) |
| 409 | Conflict with current state | Overlap with an active booking or blocked time; active-upcoming-booking limit reached; cancelling an already-started or already-cancelled booking |
| 422 | Invalid request values | Missing/malformed required fields; end <= start; timezone-bearing times; booking start in the past; duration over 2 hours; invalid filter/sort values |

Application-raised errors use FastAPI's `{"detail": "..."}` shape with a clear
reason. Automatic request-validation errors may retain FastAPI's standard
`{"detail": [...]}` list; clients must use the status rather than parse prose.
For protected endpoints, check authentication before business rules. After
request validation, check resource existence, then ownership/bookable permission,
then booking state, then applicable business limits. Thus an authenticated student
cannot inspect another user's cancellation eligibility via a 409 response.
Malformed request fields may produce 422 before business checks; tests isolate
one failure at a time. Owners assert the exact statuses above and verify rejected
mutations leave stored data unchanged.

## R0 - Provide the shared data layer

Owner: Mohamed | Priority: Must (shared foundation) | Due: 2026-11-02

This is the prerequisite for the ten feature Must requirements in R1-R14;
their existing IDs and priorities stay unchanged. Robin owns the model formats
and Nada owns the fake JSON fixtures, as in the team plan.

Done when:
- [ ] `app/data/` exposes one shared data-layer instance per running app, obtained through an overridable `get_data_layer()` FastAPI dependency. All feature dependencies use that same instance so writes are visible across booking, search and cancellation.
- [ ] The layer supports `list_rooms()`, `get_room(room_id)`, `list_users()`, `get_user(user_id)`, `list_bookings(room_id=None, user_id=None)`, `get_booking(booking_id)`, `list_blocked_times()` and `save_booking(booking_data)`.
- [ ] Reads return the corresponding Pydantic models from `app/models.py` (`Room`, `User`, `Booking`, `BlockedTime`), or lists of those models, matching the merged data layer. `save_booking` accepts and returns a `Booking`. `get_*` returns `None` for an unknown ID and list methods return `[]` when no records match. When both booking filters are supplied they combine with AND.
- [ ] `DATA_SOURCE=fake` is the default and reads Nada's fixtures from `data/fake/`; bookings saved during a run are kept in memory. `DATA_SOURCE=real` is an explicit unimplemented adapter slot until the external data arrives; it must not silently fall back to fake data.
- [ ] `save_booking` inserts a booking with a new ID or replaces the stored record for an existing ID, returns the saved record and never returns duplicate records for that ID, including when updating a fixture booking. The caller supplies the booking ID. A cancelled booking remains stored with status `cancelled`.
- [ ] `tests/test_data.py` covers lookup/missing IDs, room/user booking filters, create/update without duplicates, visibility of saved/cancelled records across reads, and isolated state between tests. Features never open the JSON files directly.
- [ ] The data layer is merged by 2 November, so Behiry can use it for R1/R2 by 9 November. Integration with booking/search/cancellation is checked when those features are delivered on 16 November.

## R1 - Prevent overlapping active bookings

Owner: Behiry | Priority: Must | Due: 2026-11-09

Done when:
- [ ] The shared conflict checker rejects overlap with an active booking for the same room.
- [ ] Partial overlap, full containment, identical intervals and enclosing intervals are covered by tests.
- [ ] Back-to-back intervals, bookings for a different room and cancelled bookings do not conflict.
- [ ] The checker reads through R0's shared data layer; its unit tests pass and it is merged by 9 November. R4/R8 verify booking/search integration by 16 November and return 409 for rejected booking conflicts.

## R2 - Respect blocked times

Owner: Behiry | Priority: Must | Due: 2026-11-09

Done when:
- [ ] Maintenance and exam intervals block the affected room using the same overlap rule as R1.
- [ ] Boundary-touching intervals and blocks in other rooms do not conflict.
- [ ] The shared availability checker considers both active bookings and blocked times.
- [ ] Tests cover overlap, no overlap and interval boundaries.

## R3 - Show a room's occupied intervals

Owner: Behiry | Priority: Should | Due: 2026-11-23

Done when:
- [ ] `GET /rooms/{id}/availability?start=...&end=...` returns active bookings and blocked times overlapping the requested interval.
- [ ] Cancelled bookings and non-overlapping intervals are excluded; entries retain their original start and end times.
- [ ] An unknown room returns 404; missing or invalid times return 422.
- [ ] Tests cover a mixed response, an empty interval and invalid inputs.

## R4 - Create a booking

Owner: Robin | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `POST /bookings` uses the shared `get_current_user()` dependency, creates a booking for that user and returns its unique ID. A missing/empty/unknown header returns 401.
- [ ] The saved booking contains room ID, user ID, start, end, active status and optional title.
- [ ] Validation (R5) and conflict checking (R1/R2) happen before saving through the data layer.
- [ ] Tests verify successful persistence and that conflicting/rejected requests create no booking.

## R5 - Validate booking inputs

Owner: Robin | Priority: Must | Due: 2026-11-16

Done when:
- [ ] Return 422 for end <= start, start < injected current Berlin time or timezone-bearing times; return 404 for an unknown room and 403 for a non-bookable room.
- [ ] Reject durations greater than `MAX_BOOKING_DURATION` (2 hours); exactly 2 hours is allowed.
- [ ] Use the shared `app.clock.now` dependency once per request and pass its value to validation; tests override it. Overlong duration returns 422.
- [ ] Tests cover each rejection, exactly 2 hours and a duration just over the limit; no invalid request is saved.

## R6 - Limit a user's active upcoming bookings

Owner: Robin | Priority: Should | Due: 2026-11-23

Done when:
- [ ] Before creation, count the user's active bookings whose start is strictly after current Berlin local time.
- [ ] Return 409 when the count is already `MAX_ACTIVE_BOOKINGS_PER_USER` (3), using the same injected `now` value as R5.
- [ ] Cancelled, already-started and other users' bookings do not count.
- [ ] Tests verify a third upcoming booking succeeds and a fourth is rejected. Apply the same limit to students and admins.

## R7 - List and search bookable rooms

Owner: Hawary | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `GET /rooms` returns only bookable rooms obtained from the data layer, sorted by name ignoring case, then by ID for tied names.
- [ ] Optional `q` matches a substring of either room name OR building, ignoring case. Leading/trailing whitespace is trimmed.
- [ ] Missing, empty or whitespace-only `q` lists all bookable rooms; no matches returns an empty list.
- [ ] Nada's filters compose with this search using AND, without mutating the source data.
- [ ] Unit and endpoint tests cover name/building matching, case, ordering, excluded rooms and empty results.

## R8 - Find free rooms for a time range

Owner: Hawary | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `GET /rooms/free?start=...&end=...` returns bookable rooms that Behiry's shared checker reports as free for the entire interval.
- [ ] Results use the same name ordering as R7; optional `q` uses the same matching rules.
- [ ] Required times follow the shared TimeRange contract; missing/invalid values return 422. Valid historical intervals may be searched; booking restrictions remain in R5.
- [ ] Integration tests verify overlapping active bookings and blocks are excluded, cancelled bookings do not block, and back-to-back use is allowed.
- [ ] Search reads rooms through the data layer and does not duplicate the conflict algorithm.

## R9 - Filter by minimum capacity

Owner: Nada | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `GET /rooms?min_capacity=N` keeps rooms with capacity >= N, combined with search and other filters.
- [ ] Omitted or empty capacity applies no restriction; zero means no minimum; negative or non-integer values return 422.
- [ ] Tests cover equal capacity, greater/lower capacity, missing/empty values and invalid values.

## R10 - Filter by building and equipment

Owner: Nada | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `building` is a trimmed, case-insensitive exact building match; this is distinct from the substring `q` search.
- [ ] `equipment` accepts a comma-separated list, trims each item, ignores empty items and compares case-insensitively.
- [ ] A room must contain ALL requested equipment items. Repeated items have no additional effect.
- [ ] Empty filters are ignored; building, equipment, capacity and query constraints combine with AND.
- [ ] Tests cover multiple items, absent equipment, case, whitespace and combined filters.

## R11 - Choose result ordering

Owner: Nada | Priority: Could | Due: 2026-11-23

Done when:
- [ ] `GET /rooms?sort=name` uses R7's default ascending name ordering.
- [ ] `sort=capacity` sorts largest first, then case-insensitive name and ID for ties.
- [ ] Missing sort defaults to name; unsupported sort values return 422.
- [ ] Tests verify both modes and tie handling. Default name sorting remains part of R7 even before this optional feature.

## R12 - List my upcoming bookings

Owner: Mohamed | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `GET /bookings/me` uses shared `get_current_user()` and `now()` dependencies and returns only that user's active bookings with start strictly after the injected time; invalid/missing authentication returns 401.
- [ ] Results are ordered by start ascending, then ID for equal start times.
- [ ] Other users' bookings, cancelled bookings and already-started bookings are excluded; no matches returns an empty list.
- [ ] Tests use a controlled clock and verify ownership, status, time boundaries and ordering.

## R13 - Cancel an eligible booking

Owner: Mohamed | Priority: Must | Due: 2026-11-16

Done when:
- [ ] `POST /bookings/{id}/cancel` uses shared `get_current_user()` and `now()` dependencies. It permits an owner to cancel their active future booking and an admin to cancel another user's active future booking.
- [ ] The admin exception concerns ownership only: already-started and already-cancelled bookings are rejected for every role, as specified in the member task sheet.
- [ ] Set status to cancelled through the data layer and keep the record for analytics; never delete it.
- [ ] Return 401 for invalid/missing authentication, 404 for a missing booking, 403 for a non-owner student, and 409 for an already-started or already-cancelled booking, following the shared error precedence.
- [ ] Tests verify owner/admin access, denial to another student, missing IDs, repeated cancellation and start-time boundary.

## R14 - Enforce the cancellation deadline

Owner: Mohamed | Priority: Could | Due: 2026-11-23

Done when:
- [ ] When R14 is implemented, allow cancellation only if `start - now >= CANCEL_DEADLINE` (30 minutes), in addition to R13's checks.
- [ ] Use the shared injected `now` value. Exactly 30 minutes is allowed; less than 30 minutes returns 403 after R13's state/ownership checks. Apply the same deadline to admins.
- [ ] Tests cover exactly at, before and after the cutoff with a controlled clock.
- [ ] R13 works without this optional restriction until all Must requirements are complete.
