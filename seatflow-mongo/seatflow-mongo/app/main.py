import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app import services
from app.api import (
    auth_router,
    bookings_router,
    events_router,
    holds_router,
    organiser_router,
)
from app.db import init_indexes

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_indexes()
    sweeper = asyncio.create_task(services.expiry_sweeper())
    yield
    sweeper.cancel()


app = FastAPI(title="Reserva", version="1.0.0", lifespan=lifespan)

for router in (auth_router, events_router, holds_router, bookings_router, organiser_router):
    app.include_router(router, prefix="/api")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}