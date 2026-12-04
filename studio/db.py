"""Storage and the quote intake transaction."""

from datetime import datetime, timezone
from os import getenv

from dotenv import load_dotenv
from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, create_engine, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from studio.schemas import QuoteInput, Status, studio_today

load_dotenv()


class Base(DeclarativeBase):
    pass


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    details: Mapped[dict] = mapped_column(JSON)
    flags: Mapped[list[str]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Activity(Base):
    __tablename__ = "activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def make_engine(url: str | None = None):
    url = url or getenv("DATABASE_URL") or "sqlite:///./register.db"
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if getenv("RENDER") == "true" and not url.startswith("postgresql+psycopg://"):
        raise RuntimeError("Render requires a persistent PostgreSQL DATABASE_URL.")
    return create_engine(url, pool_pre_ping=True)


def production_flags(data: QuoteInput) -> list[str]:
    flags = []
    if data.artwork == "needed":
        flags.append("Design help")
    elif data.artwork != "ready":
        flags.append("Artwork pending")
    if not data.size or not data.sides:
        flags.append("Specs to confirm")
    if data.due and (data.due - studio_today()).days <= 2:
        flags.append("Urgent · deadline within 2 days")
    return flags


def save_quote(db: Session, data: QuoteInput) -> tuple[str, bool]:
    quote_id = str(data.requestId)
    details = data.model_dump(mode="json", exclude={"requestId"})
    existing = db.get(Quote, quote_id)
    if existing:
        if existing.details != details:
            raise ValueError("This request was already saved. Use the original details to retry.")
        return existing.reference, False
    if data.due and data.due < studio_today():
        raise ValueError("Choose today or a future date.")

    reference = "RG-" + data.requestId.hex.upper()
    flags = production_flags(data)
    now = datetime.now(timezone.utc)
    db.add(Quote(id=quote_id, reference=reference, details=details, flags=flags, created_at=now))
    try:
        db.flush()
        db.add(Activity(quote_id=quote_id, message="New quote · " + (", ".join(flags) or "ready for review"), created_at=now))
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(Quote, quote_id)
        if existing is None:
            raise
        if existing.details != details:
            raise ValueError("This request was already saved. Use the original details to retry.") from None
        return existing.reference, False
    return reference, True


def inbox_data(db):
    quotes = list(db.scalars(select(Quote).order_by(Quote.created_at.desc(), Quote.id)))
    counts = {status: 0 for status in ("new", "reviewing", "closed")}
    for quote in quotes:
        counts[quote.status] += 1
    events = db.execute(
        select(Activity, Quote.reference)
        .join(Quote)
        .order_by(Activity.id.desc())
        .limit(30)
    )
    return {
        "quotes": [
            dict(quote.details, id=quote.id, reference=quote.reference, flags=quote.flags, status=quote.status)
            for quote in quotes
        ],
        "counts": counts,
        "events": [
            {"reference": reference, "message": event.message,
             "created_at": event.created_at.replace(tzinfo=timezone.utc).isoformat()}
            for event, reference in events
        ],
    }


def change_status(db: Session, quote_id: str, status: Status) -> bool:
    changed = db.execute(
        update(Quote).where(Quote.id == quote_id, Quote.status != status).values(status=status)
    )
    if not changed.rowcount:
        return db.get(Quote, quote_id) is not None
    db.add(Activity(quote_id=quote_id, message=f"Status changed to {status.title()}", created_at=datetime.now(timezone.utc)))
    db.commit()
    return True


if __name__ == "__main__":
    Base.metadata.create_all(make_engine())
