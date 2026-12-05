import asyncio
import logging
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.config import HOLD_TTL_MINUTES
from app.db import db
from app.schemas import EventIn, EventUpdate, HoldIn, LoginIn, RegisterIn
from app.security import create_token, hash_password, verify_password

logger = logging.getLogger("seatflow")


# ---------- helpers ----------

def now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def to_oid(value: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail="Not found")


def clean(doc: dict | None) -> dict | None:
    """Rename _id to id and stringify it so the document serialises to JSON."""
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


# ---------- auth ----------

async def register_user(data: RegisterIn) -> str:
    doc = {
        "name": data.name,
        "email": data.email.lower(),
        "password_hash": hash_password(data.password),
        "role": data.role,
        "created_at": now(),
    }
    try:
        res = await db.users.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Email already registered")
    return str(res.inserted_id)


async def login_user(data: LoginIn) -> str:
    user = await db.users.find_one({"email": data.email.lower()})
    if not user or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return create_token(str(user["_id"]), user["role"])

async def get_me(user_id: str) -> dict:
    doc = await db.users.find_one({"_id": to_oid(user_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "id": str(doc["_id"]),
        "name": doc["name"],
        "email": doc["email"],
        "role": doc["role"],
        "created_at": doc["created_at"],
    }

# ---------- events ----------

async def create_event(organiser_id: str, data: EventIn) -> dict:
    doc = {
        **data.model_dump(),
        "starts_at": ensure_utc(data.starts_at),
        "organiser_id": organiser_id,
        "seats_available": data.capacity,  # inventory lives on the event document
        "status": "published",
        "created_at": now(),
    }
    res = await db.events.insert_one(doc)
    doc["_id"] = res.inserted_id
    return clean(doc)


async def list_events(skip: int, limit: int) -> list[dict]:
    cursor = (
        db.events.find({"status": "published", "starts_at": {"$gt": now()}})
        .sort("starts_at", 1)
        .skip(skip)
        .limit(limit)
    )
    return [clean(doc) async for doc in cursor]


async def get_event(event_id: str) -> dict:
    doc = await db.events.find_one({"_id": to_oid(event_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Event not found")
    return clean(doc)


async def list_organiser_events(organiser_id: str) -> list[dict]:
    cursor = db.events.find({"organiser_id": organiser_id}).sort("starts_at", 1)
    return [clean(doc) async for doc in cursor]


async def update_event(organiser_id: str, event_id: str, data: EventUpdate) -> dict:
    oid = to_oid(event_id)
    changes = data.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to update")

    if "capacity" not in changes:
        doc = await db.events.find_one_and_update(
            {"_id": oid, "organiser_id": organiser_id},
            {"$set": changes},
            return_document=ReturnDocument.AFTER,
        )
    else:
        current = await db.events.find_one({"_id": oid, "organiser_id": organiser_id})
        if not current:
            raise HTTPException(status_code=404, detail="Event not found")
        delta = changes["capacity"] - current["capacity"]
        # Shrinking is allowed only if enough seats are free, so no held or sold seat is lost.
        # The filter below makes this check and the update a single atomic operation.
        doc = await db.events.find_one_and_update(
            {
                "_id": oid,
                "organiser_id": organiser_id,
                "capacity": current["capacity"],
                "seats_available": {"$gte": max(0, -delta)},
            },
            {"$set": changes, "$inc": {"seats_available": delta}},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            raise HTTPException(
                status_code=409,
                detail="Capacity cannot go below seats already held or sold, or was changed concurrently",
            )
    if doc is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return clean(doc)


async def event_stats(event_id: str, organiser_id: str) -> dict:
    event = await db.events.find_one({"_id": to_oid(event_id), "organiser_id": organiser_id})
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    agg = await db.bookings.aggregate([
        {"$match": {"event_id": event_id, "status": "confirmed"}},
        {"$group": {
            "_id": None,
            "bookings": {"$sum": 1},
            "seats_sold": {"$sum": "$quantity"},
            "revenue": {"$sum": {"$multiply": ["$quantity", "$unit_price"]}},
        }},
    ]).to_list(1)
    totals = agg[0] if agg else {"bookings": 0, "seats_sold": 0, "revenue": 0}
    totals.pop("_id", None)

    return {
        "event_id": event_id,
        "capacity": event["capacity"],
        "seats_available": event["seats_available"],
        "active_holds": await db.holds.count_documents({"event_id": event_id, "status": "active"}),
        **totals,
    }


# ---------- holds ----------

async def release_expired_holds() -> int:
    """Atomically mark each expired hold as 'expired' and return its seats."""
    released = 0
    while True:
        hold = await db.holds.find_one_and_update(
            {"status": "active", "expires_at": {"$lte": now()}},
            {"$set": {"status": "expired"}},
            return_document=ReturnDocument.BEFORE,
        )
        if hold is None:
            return released
        await db.events.update_one(
            {"_id": to_oid(hold["event_id"])},
            {"$inc": {"seats_available": hold["quantity"]}},
        )
        released += 1


async def expiry_sweeper(interval_seconds: int = 30) -> None:
    while True:
        try:
            await release_expired_holds()
        except Exception:
            logger.exception("Hold expiry sweep failed")
        await asyncio.sleep(interval_seconds)


async def create_hold(user_id: str, data: HoldIn) -> dict:
    await release_expired_holds()  # seats freed by expired holds become visible first

    # Atomic check-and-decrement: succeeds only if enough seats remain
    event = await db.events.find_one_and_update(
        {
            "_id": to_oid(data.event_id),
            "status": "published",
            "starts_at": {"$gt": now()},
            "seats_available": {"$gte": data.quantity},
        },
        {"$inc": {"seats_available": -data.quantity}},
        return_document=ReturnDocument.AFTER,
    )
    if event is None:
        raise HTTPException(status_code=409, detail="Not enough seats or event unavailable")

    created = now()
    hold = {
        "user_id": user_id,
        "event_id": data.event_id,
        "quantity": data.quantity,
        "status": "active",
        "created_at": created,
        "expires_at": created + timedelta(minutes=HOLD_TTL_MINUTES),
    }
    try:
        res = await db.holds.insert_one(hold)
    except Exception:
        # Compensate: the seats were taken but the hold was never saved
        await db.events.update_one(
            {"_id": event["_id"]}, {"$inc": {"seats_available": data.quantity}}
        )
        raise
    hold["_id"] = res.inserted_id
    return clean(hold)


async def list_holds(user_id: str) -> list[dict]:
    cursor = db.holds.find({"user_id": user_id}).sort("created_at", -1)
    return [clean(doc) async for doc in cursor]


async def cancel_hold(user_id: str, hold_id: str) -> dict:
    hold = await db.holds.find_one_and_update(
        {"_id": to_oid(hold_id), "user_id": user_id, "status": "active"},
        {"$set": {"status": "cancelled"}},
        return_document=ReturnDocument.AFTER,
    )
    if hold is None:
        raise HTTPException(status_code=409, detail="Hold cannot be cancelled")
    await db.events.update_one(
        {"_id": to_oid(hold["event_id"])}, {"$inc": {"seats_available": hold["quantity"]}}
    )
    return clean(hold)


# ---------- bookings ----------

async def _find_by_key(user_id: str, key: str) -> dict | None:
    return await db.bookings.find_one({"user_id": user_id, "idempotency_key": key})


async def confirm_booking(user_id: str, hold_id: str, idem_key: str) -> tuple[dict, bool]:
    """Returns (booking, created). Retrying with the same key returns the same booking."""
    if prior := await _find_by_key(user_id, idem_key):
        return clean(prior), False

    # Only an active, unexpired hold owned by this user can be converted
    hold = await db.holds.find_one_and_update(
        {
            "_id": to_oid(hold_id),
            "user_id": user_id,
            "status": "active",
            "expires_at": {"$gt": now()},
        },
        {"$set": {"status": "confirmed"}},
        return_document=ReturnDocument.AFTER,
    )
    if hold is None:
        # A concurrent request with the same key may have just won the race
        if prior := await _find_by_key(user_id, idem_key):
            return clean(prior), False
        raise HTTPException(status_code=409, detail="Hold is missing, expired or already used")

    event = await db.events.find_one({"_id": to_oid(hold["event_id"])})
    booking = {
        "user_id": user_id,
        "hold_id": hold_id,
        "event_id": hold["event_id"],
        "quantity": hold["quantity"],
        "unit_price": event["price"],  # snapshot the price at purchase time
        "status": "confirmed",
        "idempotency_key": idem_key,
        "created_at": now(),
    }
    try:
        res = await db.bookings.insert_one(booking)
    except DuplicateKeyError:
        if prior := await _find_by_key(user_id, idem_key):
            return clean(prior), False
        raise HTTPException(status_code=409, detail="Hold already converted")
    booking["_id"] = res.inserted_id
    return clean(booking), True


async def list_bookings(user_id: str, status: str | None) -> list[dict]:
    query: dict = {"user_id": user_id}
    if status:
        query["status"] = status
    cursor = db.bookings.find(query).sort("created_at", -1)
    return [clean(doc) async for doc in cursor]


async def cancel_booking(user_id: str, booking_id: str) -> dict:
    booking = await db.bookings.find_one({"_id": to_oid(booking_id), "user_id": user_id})
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    event = await db.events.find_one({"_id": to_oid(booking["event_id"])})
    if ensure_utc(event["starts_at"]) <= now():
        raise HTTPException(status_code=409, detail="Event has already started")

    # Atomically flip confirmed -> cancelled so seats are returned exactly once
    updated = await db.bookings.find_one_and_update(
        {"_id": booking["_id"], "status": "confirmed"},
        {"$set": {"status": "cancelled", "cancelled_at": now()}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Booking already cancelled")
    await db.events.update_one(
        {"_id": event["_id"]}, {"$inc": {"seats_available": booking["quantity"]}}
    )
    return clean(updated)
