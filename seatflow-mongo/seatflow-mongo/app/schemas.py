from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="customer", pattern="^(customer|organiser)$")


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class EventIn(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str = ""
    venue: str = Field(min_length=2, max_length=200)
    starts_at: datetime
    capacity: int = Field(gt=0, le=100_000)
    price: float = Field(ge=0, default=0)


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=150)
    description: str | None = None
    venue: str | None = Field(default=None, min_length=2, max_length=200)
    price: float | None = Field(default=None, ge=0)
    capacity: int | None = Field(default=None, gt=0, le=100_000)


class HoldIn(BaseModel):
    event_id: str
    quantity: int = Field(ge=1, le=10)


class BookingIn(BaseModel):
    hold_id: str
