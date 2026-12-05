"""Avanço automático das ações do app (H10). Nunca toca em cancelamento (Q5)."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.database import Sessions
from app.core.errors import InvalidTransition
from app.models import Order
from app.repositories.orders import OrderRepository
from app.services.event_service import EventService
from app.services.order_service import OrderService
from app.services.webhook_service import WebhookService

logger = logging.getLogger("oa.auto")


def next_action(order: Order) -> str | None:
    """Nunca executa ação do Software Service nem toca em cancelamento (Q5)."""
    if order.cancel_pending:
        return None
    if order.status in ("DELIVERED", "PICKED_UP"):
        return "conclude"
    delivery = order.payload.get("delivery", {})
    if order.status == "DISPATCHED" and delivery.get("deliveredBy") == "MARKETPLACE":
        return "appDelivered"
    return None


class AutoAdvance:
    def __init__(
        self,
        sessions: Sessions,
        settings: Settings,
        app_id: str,
        webhooks: WebhookService,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._app_id = app_id
        self._webhooks = webhooks

    async def step(self) -> None:
        """Avança um passo de cada pedido elegível."""
        async with self._sessions() as session:
            order_ids = await OrderRepository(session).ids_with_status(
                ("DELIVERED", "PICKED_UP", "DISPATCHED")
            )
        for order_id in order_ids:
            async with self._sessions() as session:
                order = await OrderRepository(session).get_one(order_id)
                if action := next_action(order):
                    orders = self._orders(session)
                    try:
                        await orders.act(order, action, origin="AUTO")
                    except InvalidTransition, StaleDataError:
                        logger.info("Pedido %s mudou durante o avanço automático", order_id)

    async def run(self, stop: asyncio.Event) -> None:
        """Roda até `stop`; nunca é cancelado no meio de uma operação do banco."""
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), self._settings.auto_intervalo)
                return
            except TimeoutError:
                pass
            try:
                await self.step()
            except Exception:
                logger.exception("Falha no avanço automático")

    def _orders(self, session: AsyncSession) -> OrderService:
        events = EventService(session, self._settings, self._app_id, self._webhooks)
        return OrderService(session, events)
