"""Criação de pedidos e aplicação das ações do Software Service e do app."""

import json
import random
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from oa import spec
from oa.context import Context
from oa.errors import BadRequest, NotFound
from oa.models import Merchant, Order
from oa.services import catalog, events, merchants, order_factory, state_machine

EXAMPLE_WARNING = "Sem cardápio válido do merchant: pedido gerado com o cardápio de exemplo"
STALE_WARNING = "A releitura do cardápio falhou: usando o último cardápio válido"


async def get(session: AsyncSession, order_id: str, merchant_id: str) -> Order:
    order = await session.get(Order, order_id)
    if order is None or order.merchant_id != merchant_id:
        # Não revela a existência de pedido de outro merchant.
        raise NotFound("Pedido não encontrado")
    return order


async def find(session: AsyncSession, reference: str | None) -> Order:
    """Busca usada pelo simulador: UUID ou displayId."""
    if not reference:
        raise BadRequest("Informe PEDIDO=<uuid ou displayId>")
    query = select(Order).where(or_(Order.id == reference, Order.display_id == reference))
    found = list(await session.scalars(query.limit(2)))
    if not found:
        raise NotFound(f"Pedido {reference} não encontrado")
    if len(found) > 1:
        raise BadRequest(f"displayId {reference} existe em mais de um merchant: use o UUID")
    return found[0]


async def load_menu(
    context: Context, session: AsyncSession, merchant: Merchant
) -> tuple[dict[str, Any], str | None]:
    """Cardápio para gerar pedidos e o aviso, se não for o atual do merchant."""
    read = await merchants.current_menu(session, merchant.id)
    warning = None
    if merchant.get_merchant_url and (read is None or merchants.expired(read)):
        latest = await merchants.read_menu(
            context.sessions, context.client, merchant.id, context.settings.merchant_timeout
        )
        await session.refresh(merchant)
        if latest.status == "SUCCESS":
            read = await merchants.current_menu(session, merchant.id)
        elif read:
            warning = STALE_WARNING
    if read:
        return read.payload, warning
    return _example_menu(), EXAMPLE_WARNING


def _example_menu() -> dict[str, Any]:
    return json.loads(order_factory.EXAMPLE_PATH.read_text(encoding="utf-8"))


async def create(
    context: Context,
    session: AsyncSession,
    merchant: Merchant,
    *,
    order_type: str | None,
    delivered_by: str,
    payment: str,
) -> tuple[Order, str | None]:
    menu, warning = await load_menu(context, session, merchant)
    if merchant.status != "AVAILABLE":
        raise BadRequest("O merchant está fechado (status UNAVAILABLE)")
    if not order_type:
        offered = catalog.offered_types(menu)
        if not offered:
            raise BadRequest("O cardápio não tem nenhum serviço disponível")
        order_type = random.choice(offered)
    merchant.order_count += 1
    payload = order_factory.build_order(
        menu,
        merchant_id=merchant.id,
        order_type=order_type,
        display_id=f"{merchant.order_count:04d}",
        app_id=context.app_id,
        delivered_by=delivered_by,
        payment=payment,
        delivery_fee=context.settings.taxa_entrega,
    )
    spec.check("Order", payload)
    order = Order(
        id=payload["id"],
        merchant_id=merchant.id,
        display_id=payload["displayId"],
        type=order_type,
        status="CREATED",
        payload=payload,
    )
    session.add(order)
    await session.flush()
    await _publish(context, session, order, "CREATED", origin="APP")
    return order, warning


async def act(
    context: Context,
    session: AsyncSession,
    order: Order,
    action: str,
    *,
    origin: str,
    request: dict[str, Any] | None = None,
) -> str:
    """Executa uma ação da máquina de estados e publica o evento resultante.

    `request` é o corpo de requestCancellation ou de uma negação de cancelamento.
    """
    outcome = state_machine.apply(
        action,
        status=order.status,
        order=order.payload,
        cancel_pending=order.cancel_pending,
        cancel_denied=order.cancel_denied,
    )
    metadata = _metadata(order, action, outcome.event_type, request)
    if action == "requestCancellation":
        order.cancel_request = request
    elif action == "appCancelRequest":
        order.cancel_request = metadata
    order.status = outcome.status
    order.cancel_pending = outcome.cancel_pending
    order.cancel_denied = outcome.cancel_denied
    await _publish(context, session, order, outcome.event_type, origin=origin, metadata=metadata)
    return outcome.event_type


def _metadata(
    order: Order, action: str, event_type: str, request: dict[str, Any] | None
) -> dict[str, str] | None:
    if "CANCEL" not in event_type:
        return None
    if action == "requestCancellation":
        return {"code": request["code"], "reason": request["reason"]}
    if action == "appCancelRequest":
        return {"code": "CONSUMER_CANCELLATION_REQUESTED", "reason": "Cliente pediu o cancelamento"}
    if action == "appCancel":
        return {"code": "CONSUMER_CANCELLATION_REQUESTED", "reason": "Cliente cancelou o pedido"}
    original = {key: order.cancel_request[key] for key in ("code", "reason")}
    if action in ("denyCancellation", "appDenyCancellation") and request:
        # A3: o code continua o do pedido original; a recusa vai no reason.
        original["reason"] = f"{request['reason']} ({request['code']})"
    return original


async def _publish(
    context: Context,
    session: AsyncSession,
    order: Order,
    event_type: str,
    *,
    origin: str,
    metadata: dict[str, str] | None = None,
) -> None:
    event = events.add(
        session,
        order,
        event_type,
        origin=origin,
        app_id=context.app_id,
        base_url=context.settings.public_base_url,
        metadata=metadata,
    )
    await session.commit()
    context.webhooks.enqueue(event)
