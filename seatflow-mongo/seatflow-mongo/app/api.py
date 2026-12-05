from fastapi import APIRouter, Depends, Header, Query, Response

from app import services
from app.schemas import BookingIn, EventIn, EventUpdate, HoldIn, LoginIn, RegisterIn
from app.security import current_user

auth_router = APIRouter(prefix="/auth", tags=["auth"])
events_router = APIRouter(prefix="/events", tags=["events"])
holds_router = APIRouter(prefix="/holds", tags=["holds"])
bookings_router = APIRouter(prefix="/bookings", tags=["bookings"])
organiser_router = APIRouter(prefix="/organiser", tags=["organiser"])


# ---------- auth ----------

@auth_router.post("/register", status_code=201)
async def register(data: RegisterIn):
    return {"id": await services.register_user(data)}


@auth_router.post("/login")
async def login(data: LoginIn):
    return {"access_token": await services.login_user(data), "token_type": "bearer"}


@auth_router.get("/me")
async def me(user: dict = Depends(current_user)):
    return await services.get_me(user["id"])


# ---------- public events ----------

@events_router.get("")
async def list_events(skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return await services.list_events(skip, limit)


@events_router.get("/{event_id}")
async def get_event(event_id: str):
    return await services.get_event(event_id)


# ---------- holds ----------

@holds_router.post("", status_code=201)
async def create_hold(data: HoldIn, user: dict = Depends(current_user)):
    return await services.create_hold(user["id"], data)


@holds_router.get("")
async def my_holds(user: dict = Depends(current_user)):
    return await services.list_holds(user["id"])


@holds_router.post("/{hold_id}/cancel")
async def cancel_hold(hold_id: str, user: dict = Depends(current_user)):
    return await services.cancel_hold(user["id"], hold_id)


# ---------- bookings ----------

@bookings_router.post("", status_code=201)
async def confirm_booking(
    data: BookingIn,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=128),
    user: dict = Depends(current_user),
):
    booking, created = await services.confirm_booking(user["id"], data.hold_id, idempotency_key)
    response.status_code = 201 if created else 200  # 200 = replay of an earlier request
    return booking


@bookings_router.get("")
async def my_bookings(
    status: str | None = Query(None, pattern="^(confirmed|cancelled)$"),
    user: dict = Depends(current_user),
):
    return await services.list_bookings(user["id"], status)


@bookings_router.post("/{booking_id}/cancel")
async def cancel_booking(booking_id: str, user: dict = Depends(current_user)):
    return await services.cancel_booking(user["id"], booking_id)


# ---------- hosting events ----------

@organiser_router.get("/events")
async def my_events(user: dict = Depends(current_user)):
    return await services.list_organiser_events(user["id"])


@organiser_router.post("/events", status_code=201)
async def create_event(data: EventIn, user: dict = Depends(current_user)):
    return await services.create_event(user["id"], data)


@organiser_router.patch("/events/{event_id}")
async def update_event(event_id: str, data: EventUpdate, user: dict = Depends(current_user)):
    return await services.update_event(user["id"], event_id, data)


@organiser_router.get("/events/{event_id}/stats")
async def event_stats(event_id: str, user: dict = Depends(current_user)):
    return await services.event_stats(event_id, user["id"])