from typing import Any

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import timestamp
from app.models.base import Base


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    display_id: Mapped[str]
    type: Mapped[str]
    status: Mapped[str] = mapped_column(default="CREATED")
    # Quem pediu o cancelamento ainda sem resposta: "SS" ou "APP".
    cancel_pending: Mapped[str | None]
    cancel_request: Mapped[dict[str, Any] | None]
    cancel_denied: Mapped[bool] = mapped_column(default=False)
    payload: Mapped[dict[str, Any]]
    created_at: Mapped[str] = mapped_column(default=timestamp)
    updated_at: Mapped[str] = mapped_column(default=timestamp, onupdate=timestamp)
    version: Mapped[int] = mapped_column(default=1)

    # Impede que duas ações simultâneas partam do mesmo estado.
    __mapper_args__ = {"version_id_col": version}


class ReceivedBody(Base):
    """Corpo enviado pelo Software Service numa ação aceita."""

    __tablename__ = "received_bodies"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    action: Mapped[str]
    body: Mapped[dict[str, Any]]
    received_at: Mapped[str] = mapped_column(default=timestamp)
