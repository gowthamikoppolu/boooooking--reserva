"""Adds sample events and an organiser account. Safe to run more than once."""
import asyncio
from datetime import datetime, timedelta, timezone

from app.db import db, init_indexes
from app.security import hash_password

ORGANISER_EMAIL = "organiser@reserva.dev"
ORGANISER_PASSWORD = "organiser123"
IST = timezone(timedelta(hours=5, minutes=30))

SAMPLE_EVENTS = [
    {"title": "Sunset Acoustic Sessions: Courtyard Live", "venue": "The Courtyard Amphitheatre, Hyderabad",
     "days": 2, "hour": 18, "minute": 30, "capacity": 120, "seats_left": 120, "price": 499,
     "description": "An intimate evening of unplugged indie-folk and acoustic performances under the stars."},
    {"title": "Distributed Systems & Cloud Scale Summit", "venue": "Tech Hall, Convention Centre, Bengaluru",
     "days": 5, "hour": 9, "minute": 30, "capacity": 300, "seats_left": 240, "price": 1500,
     "description": "Deep-dive keynotes on database concurrency, idempotent APIs and scaling services."},
    {"title": "Product Design Systems & Prototyping Lab", "venue": "Innovation Hub, Bengaluru",
     "days": 9, "hour": 14, "minute": 0, "capacity": 60, "seats_left": 4, "price": 899,
     "description": "A hands-on afternoon covering design tokens, accessible theming and rapid prototyping."},
    {"title": "Indie Film Night: Short Stories", "venue": "Cineplex Hall, Chennai",
     "days": 8, "hour": 19, "minute": 0, "capacity": 80, "seats_left": 80, "price": 299,
     "description": "A curated programme of award-winning short films, followed by a Q&A with the directors."},
    {"title": "Startup Pitch Night", "venue": "Startup Garage, Pune",
     "days": 12, "hour": 17, "minute": 0, "capacity": 60, "seats_left": 35, "price": 0,
     "description": "Early-stage founders pitch to investors and mentors. Free entry, limited seats."},
    {"title": "Jazz on the Rooftop", "venue": "Skyline Terrace, Delhi",
     "days": 16, "hour": 20, "minute": 0, "capacity": 50, "seats_left": 0, "price": 799,
     "description": "A live jazz quartet on an open-air terrace. This show is sold out."},
]


async def main():
    await init_indexes()

    organiser = await db.users.find_one({"email": ORGANISER_EMAIL})
    if organiser is None:
        res = await db.users.insert_one({
            "name": "Reserva Events",
            "email": ORGANISER_EMAIL,
            "password_hash": hash_password(ORGANISER_PASSWORD),
            "role": "organiser",
            "created_at": datetime.now(timezone.utc),
        })
        organiser_id = str(res.inserted_id)
    else:
        organiser_id = str(organiser["_id"])

    if await db.events.count_documents({"organiser_id": organiser_id}) > 0:
        print("Sample events already exist. Nothing to add.")
        return

    today = datetime.now(IST).date()
    docs = []
    for ev in SAMPLE_EVENTS:
        day = today + timedelta(days=ev["days"])
        starts = datetime(day.year, day.month, day.day, ev["hour"], ev["minute"], tzinfo=IST)
        docs.append({
            "title": ev["title"],
            "description": ev["description"],
            "venue": ev["venue"],
            "starts_at": starts,
            "capacity": ev["capacity"],
            "seats_available": ev["seats_left"],
            "price": ev["price"],
            "organiser_id": organiser_id,
            "status": "published",
            "created_at": datetime.now(timezone.utc),
        })

    await db.events.insert_many(docs)
    print(f"Added {len(docs)} sample events.")
    print(f"Organiser login: {ORGANISER_EMAIL} / {ORGANISER_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())