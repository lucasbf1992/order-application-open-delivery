from typing import Any

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import timestamp
from app.models.base import Base


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(primary_key=True)
    ordering_app_merchant_id: Mapped[str]
    name: Mapped[str]
    get_merchant_url: Mapped[str | None]
    api_key: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="AVAILABLE")
    onboarded: Mapped[bool] = mapped_column(default=False)
    order_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str] = mapped_column(default=timestamp)


class MerchantRead(Base):
    __tablename__ = "merchant_reads"

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    started_at: Mapped[str] = mapped_column(default=timestamp)
    last_read: Mapped[str] = mapped_column(default=timestamp)
    status: Mapped[str] = mapped_column(default="PROCESSING")
    more_info: Mapped[str | None]
    ttl: Mapped[int | None]
    payload: Mapped[dict[str, Any] | None]
