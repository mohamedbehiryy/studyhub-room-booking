# StudyHub – Room Booking (Team 1)

Room booking module for **StudyHub**, a study platform built by six student teams.
The repository root is Team 1's prototype: a FastAPI service where students can
search rooms, filter them, book a room, and cancel their bookings, with a
conflict check that stops double bookings and bookings during blocked times.

Team project (5 students) for Project Management, Technische Hochschule
Deggendorf, Prof. Jehle, WS 2026/27. Credit: **Team 1**.
My role: project manager, then Scrum Master. I built the booking conflict check.

## What it does

| Feature | Endpoint |
|---|---|
| Room search by name or building | `GET /rooms?q=...` |
| Filters: minimum capacity, building, equipment (combined with AND) | `GET /rooms?min_capacity=...&building=...&equipment=...` |
| Free rooms for a time window | `GET /rooms/free?start=...&end=...` |
| Book a room | `POST /bookings` |
| My upcoming bookings | `GET /bookings/me` |
| Cancel a booking | `POST /bookings/{id}/cancel` |
| Health check | `GET /health` |

The prototype runs on fake data in `data/fake/` (rooms, bookings, blocked
times, users) and a stand-in login: the user comes from the `X-User-Id` header.
The real login and room data were to be provided by other teams.

## Conflict check

`app/features/conflicts.py` is the single check used by booking and by the
free-room search:

- **Overlap rule:** two time ranges clash if `start1 < end2 and start2 < end1`.
  Back-to-back ranges (one ends exactly when the next starts) do **not** clash.
- **Bookings:** only *active* bookings block a room. Cancelled bookings are
  ignored, and a booking never clashes with itself (`exclude_booking_id`).
- **Blocked times:** maintenance and exam blocks use the same overlap rule.
- `find_conflicts()` returns every clashing booking and blocked time;
  an empty list means the room is free.

## Booking rules

- A booking must end after it starts, may not start in the past, and may last
  **at most 2 hours** (exactly 2 hours is allowed).
- Times are Berlin local time, sent without a timezone offset.
- Unknown room → 404, non-bookable room → 403, invalid times → 422,
  clash with a booking or blocked time → 409. A rejected request saves nothing.
- A lock around check-and-save stops two simultaneous requests from both
  booking the same slot.
- Cancelling: only the owner (or an admin) can cancel, and only before the
  booking starts; cancelling sets the status to `cancelled` instead of deleting.
- The agreed policy also includes **max 3 active upcoming bookings per user**
  and a **30-minute cancellation deadline**. These values are defined in
  `app/rules.py` but are not enforced in this prototype.

## Tech stack

Python 3.12, FastAPI, Pydantic v2, Uvicorn, pytest, httpx (see `requirements.txt`).

## Install and run

```bash
git clone <this repository>
cd studyhub-room-booking
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app
```

- http://127.0.0.1:8000/health → `{"status":"ok"}`
- http://127.0.0.1:8000/docs → interactive API docs

Example booking in `/docs`: open `POST /bookings`, set the header `X-User-Id: u-1`
and send
`{"room_id": "r-1", "start": "2027-01-18T14:00:00", "end": "2027-01-18T16:00:00", "title": "Study group"}`.

## Tests

**198 tests**, all passing.

```bash
python -m pytest -v
```

## Project structure

```
app/
  main.py            FastAPI app and routers
  rules.py           booking policy values
  models.py          Room, Booking, BlockedTime, User
  auth.py, clock.py  stand-in login and Berlin clock
  data/layer.py      data layer over the fake JSON data
  features/          conflicts, booking, cancellation, search, filters
data/fake/           fake rooms, bookings, blocked times, users
docs/requirements.md requirements R0–R14 with acceptance criteria
tests/               pytest suite
django-bookings/     Team 1's app from the shared Django project (see its README)
```

## Project history

The team first built this FastAPI prototype (198 tests). The six teams then
agreed on one shared Django application for StudyHub, and I moved the booking
conflict check into it, with 25 tests. Team 1's Django app from that shared
project is in [`django-bookings/`](django-bookings/) (189 tests, all passing
in the shared project on 28 Nov 2026). It depends
on other teams' apps, which aren't included, so it doesn't run on its own.
