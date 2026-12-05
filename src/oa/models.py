from typing import Any

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from oa.clock import timestamp


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON}


class AppConfig(Base):
    __tablename__ = "app_config"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(primary_key=True)
    ordering_app_merchant_id: Mapped[str]
    name: Mapped[str]
    client_id: Mapped[str] = mapped_column(unique=True)
    # Em texto porque é a chave do HMAC do webhook.
    client_secret: Mapped[str]
    get_merchant_url: Mapped[str | None]
    api_key: Mapped[str | None]
    orders_webhook_url: Mapped[str | None]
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


class Token(Base):
    __tablename__ = "tokens"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"))
    expires_at: Mapped[float]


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


class ReceivedBody(Base):
    """Corpo enviado pelo Software Service numa ação aceita."""

    __tablename__ = "received_bodies"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    action: Mapped[str]
    body: Mapped[dict[str, Any]]
    received_at: Mapped[str] = mapped_column(default=timestamp)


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
