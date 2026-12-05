from typing import Any

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import timestamp
from app.models.base import Base


class Event(Base):
    __tablename__ = "events"

    seq: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(unique=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    event_type: Mapped[str]
    created_at: Mapped[str]
    origin: Mapped[str]
    payload: Mapped[dict[str, Any]]
    acked_at: Mapped[str | None]


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), index=True)
    url: Mapped[str]
    attempt: Mapped[int]
    status_code: Mapped[int | None]
    error: Mapped[str | None]
    sent_at: Mapped[str] = mapped_column(default=timestamp)
    duration_ms: Mapped[int]
