"""Avanço automático das ações do app (H10)."""

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from oa.context import Context
from oa.errors import InvalidTransition
from oa.models import Order
from oa.services import orders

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


async def step(context: Context) -> None:
    """Avança um passo de cada pedido elegível."""
    async with context.sessions() as session:
        query = select(Order.id).where(Order.status.in_(("DELIVERED", "PICKED_UP", "DISPATCHED")))
        order_ids = list(await session.scalars(query))
    for order_id in order_ids:
        async with context.sessions() as session:
            order = await session.get_one(Order, order_id)
            if action := next_action(order):
                try:
                    await orders.act(context, session, order, action, origin="AUTO")
                except InvalidTransition, StaleDataError:
                    logger.info("Pedido %s mudou durante o avanço automático", order_id)


async def run(context: Context, stop: asyncio.Event) -> None:
    """Roda até `stop`; nunca é cancelado no meio de uma operação do banco."""
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), context.settings.auto_intervalo)
            return
        except TimeoutError:
            pass
        try:
            await step(context)
        except Exception:
            logger.exception("Falha no avanço automático")
