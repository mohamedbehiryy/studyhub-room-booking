# Django bookings module (Team 1)

This folder is **Team 1's `bookings` app from the shared StudyHub Django
application**. After the FastAPI prototype in the repository root, the six
StudyHub teams agreed on one shared Django project, and each team built its
own app inside it. Only Team 1's app is included here.

## It does not run on its own

The app is part of a larger project and depends on other teams' apps, which
are **not included**:

| Dependency | Owner | Used for |
|---|---|---|
| `rooms` (`Room`, `Building`, `BlockedTime`, `Equipment`) | Team 4 | Rooms a booking points to (foreign key), blocked times, equipment filter |
| `accounts` (`User`, Room Administrators role) | Team 5 | Login, the booking's user, admin permission; test helper `make_user` |
| `privacy` (`PrivacyAdapter`) | Team 5 | Data export and account deletion for bookings |
| `config` (settings, URLs) and `base.html` | shared project / Team 5 | Django settings, URL wiring, page layout |
| `calendar_notifications` (optional) | Team 3 | Calendar entry and reminder after a booking is created or cancelled; a logging stub is used when it isn't installed |

Because of this, the code and tests are shown here for reading; they can't be
run from this repository.

## What it does

| Page | Route |
|---|---|
| Room search with filters (capacity, building, equipment) and sorting | `/bookings/` |
| Free rooms for a time window | `/bookings/free/` |
| Book a room | `/bookings/book/` |
| My bookings, with cancel | `/bookings/my/` and `/bookings/<id>/cancel/` |

Other teams call it through Python functions in `bookings/services.py`
(documented in `docs/interfaces-bookings.md`):
`check_booking`, `create_booking` and `find_conflicts` (Team 2, study groups),
`list_bookings_in_window` and `cancel_bookings_in_window` (Team 4, when an admin
blocks a room), and `list_bookings_for_statistics` (Team 6, analytics, no
personal data).

## Conflict check

`bookings/features/conflicts.py`, moved from the prototype's
`app/features/conflicts.py`:

- **Overlap rule:** ranges are half-open `[start, end)`; two ranges clash if
  `start1 < end2 and start2 < end1`. Back-to-back bookings don't clash.
- **Bookings:** only *active* bookings in the same room count; cancelled
  bookings are ignored, and a booking never clashes with itself
  (`exclude_booking_id`).
- **Blocked times:** Team 4's blocked times (maintenance, exams, lectures) use
  the same rule.
- Times must be timezone-aware with `end` after `start`, otherwise
  `ValueError`.
- The data layer is passed in, so the check never reads the database itself,
  and `find_conflicts()` returns every clashing booking and blocked time
  (an empty list means the room is free).

`services.find_conflicts()` wraps it for other teams and returns only
`Conflict(kind, start, end)`, with no user data.

## Booking rules

Checked in this order by `check_booking` and `create_booking`, each with its
own error class: logged-in user; timezone-aware times with `end > start`;
room exists; room is bookable; start not in the past; **at most 2 hours**;
no overlap with an active booking or blocked time; **at most 3 active upcoming
bookings per user**.

`create_booking` checks and saves in one database transaction and locks the
room row while it does, so two requests can't both get the same slot.
Cancelling sets the status to `cancelled` (it never deletes) and is only
possible before the booking starts.

## Tests

**189 tests, all passing in the shared project on 28 Nov 2026**, in
`bookings/tests/` (18 test files), including **25 tests for the conflict
check** (`test_conflicts.py`). They need the shared project (see above) and
were run inside it with an SQLite test database:

```bash
cd web
python manage.py test bookings --settings=bookings.tests.settings
```

## Contents

```
bookings/
  models.py            Booking (foreign keys to Team 4's Room and Team 5's User)
  services.py          functions other teams call, booking rules
  features/            conflicts, search, filters, equipment, sorting, my bookings
  data/layer.py        data layer (prototype function names on the Django ORM)
  views.py, forms.py, urls.py, templates/bookings/
  notifications.py     booking events to Team 3
  privacy.py           privacy adapter (export, deletion) for Team 5
  migrations/
  management/commands/ load_rooms (forwards to Team 4's loader)
  tests/
docs/
  interfaces-bookings.md   Team 1's section of the shared interfaces document (as of 30 Nov 2026)
```

Some parts of the interface document are older than the code (for example, it
still mentions a stand-in Room model and marks the Team 4 functions as
proposed); the code is the current state.

Team project for Project Management, Technische Hochschule Deggendorf,
WS 2026/27. Credit: **Team 1**.
