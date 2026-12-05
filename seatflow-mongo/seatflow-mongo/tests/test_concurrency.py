import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ["MONGO_DB"] = "seatflow_test"  # must be set before app.db is imported

import httpx
from bson import ObjectId

from app.db import db, init_indexes
from app.main import app

PASSWORD = "password123"

# MongoDB's driver binds to the event loop it first uses, so all tests share one loop.
loop = asyncio.new_event_loop()


def run(coro):
    return loop.run_until_complete(coro)

async def reset_db():
    # Safety check: only ever drop the test database
    assert db.name == "seatflow_test", f"Refusing to reset database '{db.name}'"
    await db.client.drop_database(db.name)
    await init_indexes()


async def register_and_login(client, email, role):
    await client.post(
        "/api/auth/register",
        json={"name": "Test User", "email": email, "password": PASSWORD, "role": role},
    )
    res = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def create_event(client, org_headers, capacity):
    starts = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    res = await client.post(
        "/api/organiser/events",
        headers=org_headers,
        json={"title": "Show", "venue": "Hall A", "starts_at": starts, "capacity": capacity, "price": 10},
    )
    return res.json()["id"]


async def _no_overselling():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        org = await register_and_login(client, "org@test.com", "organiser")
        event_id = await create_event(client, org, capacity=3)

        customers = [
            await register_and_login(client, f"c{i}@test.com", "customer") for i in range(10)
        ]

        # 10 customers race for 3 seats
        results = await asyncio.gather(
            *[
                client.post("/api/holds", headers=h, json={"event_id": event_id, "quantity": 1})
                for h in customers
            ]
        )
        codes = sorted(r.status_code for r in results)
        assert codes.count(201) == 3
        assert codes.count(409) == 7

        event = await db.events.find_one({"_id": ObjectId(event_id)})
        assert event["seats_available"] == 0


async def _idempotent_confirm():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        org = await register_and_login(client, "org@test.com", "organiser")
        event_id = await create_event(client, org, capacity=5)

        cust = await register_and_login(client, "buyer@test.com", "customer")
        hold_id = (
            await client.post("/api/holds", headers=cust, json={"event_id": event_id, "quantity": 2})
        ).json()["id"]

        headers = {**cust, "Idempotency-Key": "retry-key-0001"}
        first = await client.post("/api/bookings", headers=headers, json={"hold_id": hold_id})
        second = await client.post("/api/bookings", headers=headers, json={"hold_id": hold_id})

        assert first.status_code == 201
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert await db.bookings.count_documents({}) == 1


def test_concurrent_holds_never_oversell():
    run(reset_db())
    run(_no_overselling())


def test_confirm_is_idempotent():
    run(reset_db())
    run(_idempotent_confirm())