"""Eventos: criação, publicação, polling e ack (Q1: só o ack tira o evento da fila)."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import spec
from app.core.clock import timestamp
from app.core.config import Settings
from app.models import Event, Order
from app.repositories.events import EventRepository
from app.schemas.event import AckEvent
from app.services.webhook_service import WebhookService

POLLING_LIMIT = 1000
_WITH_METADATA = {
    "CONFIRMED",
    "ORDER_CANCELLATION_REQUEST",
    "CANCELLATION_REQUESTED",
    "CANCELLATION_REQUEST_DENIED",
    "CANCELLED",
    "CANCELLED_DENIED",
}


class EventService:
    def __init__(
        self, session: AsyncSession, settings: Settings, app_id: str, webhooks: WebhookService
    ) -> None:
        self._session = session
        self._settings = settings
        self._app_id = app_id
        self._webhooks = webhooks
        self._events = EventRepository(session)

    async def publish(
        self,
        order: Order,
        event_type: str,
        *,
        origin: str,
        metadata: dict[str, str] | None = None,
    ) -> None:
        """Grava o evento, atualiza o lastEvent do pedido e agenda o aviso ao hub."""
        event = self._build(order, event_type, origin, metadata)
        self._events.add(event)
        await self._session.commit()
        self._webhooks.enqueue(event)

    def _build(
        self, order: Order, event_type: str, origin: str, metadata: dict[str, str] | None
    ) -> Event:
        payload: dict[str, Any] = {
            "eventId": str(uuid.uuid4()),
            "eventType": event_type,
            "orderId": order.id,
            "orderURL": f"{self._settings.public_base_url.rstrip('/')}/v1/orders/{order.id}",
            "createdAt": timestamp(),
            "sourceAppId": self._app_id,
        }
        if event_type in _WITH_METADATA:
            payload["metadata"] = metadata or {}
        spec.check("Event", payload)
        order.payload = {**order.payload, "lastEvent": event_type}
        return Event(
            event_id=payload["eventId"],
            order_id=order.id,
            merchant_id=order.merchant_id,
            event_type=event_type,
            created_at=payload["createdAt"],
            origin=origin,
            payload=payload,
        )

    async def poll(self, merchant_ids: set[str], types: set[str]) -> list[dict[str, Any]]:
        if types:
            await self._events.ack_other_types(merchant_ids, types)
            await self._session.commit()
        found = await self._events.pending(merchant_ids, types, POLLING_LIMIT)
        return [event.payload for event in found]

    async def acknowledge(self, acks: list[AckEvent]) -> int:
        """Marca os eventos como confirmados e devolve quantos ids foram ignorados (A9)."""
        ids = {str(ack.id) for ack in acks}
        known = await self._events.known_count(ids)
        await self._events.mark_acked(ids)
        await self._session.commit()
        return len(ids) - known
