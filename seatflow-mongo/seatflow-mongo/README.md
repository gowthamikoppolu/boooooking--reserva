# SeatFlow (FastAPI + MongoDB)

Event booking with temporary seat holds, automatic expiry, idempotent confirmation and no overselling.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker run -d -p 27017:27017 --name mongo mongo:7        # or any local MongoDB
export JWT_SECRET="change-me"
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API.

## Run tests

```bash
docker run -d -p 27017:27017 --name mongo-test mongo:7
pytest -q
```

Tests use the database `seatflow_test`, which is wiped before each test.

## Endpoints

| Method | Path | Who | Purpose |
|---|---|---|---|
| POST | /api/auth/register | anyone | Create customer or organiser |
| POST | /api/auth/login | anyone | Get JWT |
| GET | /api/events | anyone | List upcoming events |
| GET | /api/events/{id} | anyone | Event details and seats left |
| POST | /api/holds | customer | Place temporary hold |
| GET | /api/holds | customer | My holds (with `expires_at`) |
| POST | /api/holds/{id}/cancel | customer | Release an active hold |
| POST | /api/bookings | customer | Confirm hold. Requires `Idempotency-Key` header |
| GET | /api/bookings?status= | customer | Booking history, filter by status |
| POST | /api/bookings/{id}/cancel | customer | Cancel a confirmed booking before the event starts |
| GET | /api/organiser/events | organiser | My events |
| POST | /api/organiser/events | organiser | Create event |
| PATCH | /api/organiser/events/{id} | organiser | Update event (capacity changes are checked) |
| GET | /api/organiser/events/{id}/stats | organiser | Sales, active holds, seats left |

## How seat safety works

MongoDB has no cross-collection transactions without a replica set, so every seat change is a single atomic update:

- **Hold:** `find_one_and_update` on the event with `seats_available >= qty` decrements seats in one step. If the filter fails, the request gets 409.
- **Expiry:** the sweeper (and every hold request) atomically flips an expired hold to `expired` and returns its seats. Only one worker can win each hold.
- **Confirm:** the hold moves `active -> confirmed` only if it is unexpired and owned by the caller. A unique index on `bookings.hold_id` blocks double-booking.
- **Idempotency:** a unique index on `(user_id, idempotency_key)`. Retrying the same key returns the original booking with HTTP 200 and never creates a second one.
- **Capacity edits:** `seats_available` changes by the same amount as `capacity`, and only when enough seats are free, so held and sold seats are never lost.
