from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING

from app.config import MONGO_DB, MONGO_URI

# tz_aware=True makes Mongo return timezone-aware UTC datetimes
client = AsyncIOMotorClient(MONGO_URI, tz_aware=True)
db = client[MONGO_DB]


async def init_indexes() -> None:
    await db.users.create_index("email", unique=True)
    await db.events.create_index([("status", ASCENDING), ("starts_at", ASCENDING)])
    await db.holds.create_index([("status", ASCENDING), ("expires_at", ASCENDING)])
    await db.holds.create_index("user_id")
    # One booking per hold, and one booking per (user, idempotency key)
    await db.bookings.create_index("hold_id", unique=True)
    await db.bookings.create_index(
        [("user_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True
    )
    await db.bookings.create_index([("event_id", ASCENDING), ("status", ASCENDING)])
