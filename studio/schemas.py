from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Product = Literal["Flyers", "Posters", "Business cards", "Brochures", "Stickers", "Other"]
Sides = Literal["Single-sided", "Double-sided"]
Artwork = Literal["ready", "pending", "needed"]
Status = Literal["new", "reviewing", "closed"]


def studio_today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Specs(Input):
    product: Product | None = None
    quantity: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    size: Annotated[str, Field(max_length=80)] | None = None
    due: date | None = None
    sides: Sides | None = None
    artwork: Artwork | None = None

    @field_validator("product", "quantity", "size", "sides", "artwork", mode="before")
    @classmethod
    def empty_to_none(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        if isinstance(value, bool) or isinstance(value, float):
            raise ValueError("Use a whole number for quantity and text for print details.")
        return value

    @field_validator("due", mode="before")
    @classmethod
    def date_text_only(cls, value):
        if isinstance(value, str):
            value = value.strip() or None
        if isinstance(value, str) and len(value) != 10:
            raise ValueError("Use a calendar date in YYYY-MM-DD format.")
        if value is not None and not isinstance(value, (str, date)):
            raise ValueError("Use a calendar date in YYYY-MM-DD format.")
        return value


class QuoteInput(Specs):
    product: Product
    quantity: Annotated[int, Field(ge=1, le=1_000_000)]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    email: Annotated[EmailStr, Field(max_length=160)]
    notes: Annotated[str, Field(max_length=800)] = ""
    requestId: UUID


class ChatTurn(Input):
    role: Literal["user", "assistant"]
    text: Annotated[str, Field(min_length=1, max_length=1200)]


class ChatInput(Input):
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    history: Annotated[list[ChatTurn], Field(max_length=8)] = Field(default_factory=list)
    draft: Specs = Field(default_factory=Specs)


class LoginInput(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    username: Annotated[str, Field(min_length=1, max_length=80)]
    password: Annotated[str, Field(min_length=1, max_length=256)]


class StatusInput(Input):
    id: UUID
    status: Status
