"""Consultas do simulador (`/sim`, fora da spec): pedidos, webhooks e corpos recebidos."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Merchant, Order
from app.repositories.events import EventRepository
from app.repositories.merchants import MerchantRepository
from app.repositories.orders import OrderRepository
from app.repositories.webhooks import WebhookRepository


class SimulatorService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._orders = OrderRepository(session)
        self._events = EventRepository(session)
        self._webhooks = WebhookRepository(session)

    async def merchants(self) -> list[Merchant]:
        return await MerchantRepository(self._session).all()

    async def recent_orders(self) -> list[Order]:
        return await self._orders.recent(50)

    async def received(self, order_id: str) -> list[dict[str, Any]]:
        return [
            {"action": item.action, "receivedAt": item.received_at, "body": item.body}
            for item in await self._orders.received_of(order_id)
        ]

    async def history(self, order_id: str) -> list[dict[str, Any]]:
        history = []
        for event in await self._events.of_order(order_id):
            deliveries = await self._webhooks.deliveries_of(event.event_id)
            history.append(
                {
                    "eventType": event.event_type,
                    "createdAt": event.created_at,
                    "origin": event.origin,
                    "ackedAt": event.acked_at,
                    "webhook": [
                        {"attempt": d.attempt, "result": d.status_code or d.error}
                        for d in deliveries
                    ],
                }
            )
        return history
