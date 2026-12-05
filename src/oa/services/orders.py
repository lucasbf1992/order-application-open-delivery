"""Criação de pedidos e aplicação das ações do Software Service e do app."""

import json
import random
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from oa import spec
from oa.context import Context
from oa.errors import BadRequest, NotFound
from oa.models import Merchant, Order, ReceivedBody
from oa.services import catalog, events, merchants, order_factory, state_machine

EXAMPLE_WARNING = "Sem cardápio válido do merchant: pedido gerado com o cardápio de exemplo"
STALE_WARNING = "A releitura do cardápio falhou: usando o último cardápio válido"


async def get(session: AsyncSession, order_id: str) -> Order:
    if order := await session.get(Order, order_id):
        return order
    raise NotFound("Pedido não encontrado")


async def find(session: AsyncSession, reference: str | None) -> Order:
    """Busca usada pelo simulador: UUID ou displayId."""
    if not reference:
        raise BadRequest("Informe PEDIDO=<uuid ou displayId>")
    query = select(Order).where(or_(Order.id == reference, Order.display_id == reference))
    found = list(await session.scalars(query.limit(2)))
    if not found:
        raise NotFound(f"Pedido {reference} não encontrado")
    if len(found) > 1:
        raise BadRequest(f"displayId {reference} corresponde a mais de um pedido: use o UUID")
    return found[0]


async def load_menu(
    context: Context, session: AsyncSession, merchant: Merchant
) -> tuple[dict[str, Any], str | None]:
    """Cardápio para gerar pedidos e o aviso, se não for o atual do merchant."""
    read = await merchants.current_menu(session, merchant.id)
    # Libera a conexão: a releitura usa outra, e o pool é limitado.
    await session.commit()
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


async def open_store(
    context: Context, session: AsyncSession, merchant_id: str | None
) -> tuple[Merchant, dict[str, Any], str | None]:
    """Loja aberta que recebe os pedidos (a indicada ou uma sorteada), o cardápio e o aviso."""
    for merchant in await merchants.candidates(session, merchant_id):
        # A releitura de um cardápio vencido pode fechar a loja: então tenta a próxima.
        menu, warning = await load_menu(context, session, merchant)
        if merchant.status == "AVAILABLE":
            return merchant, menu, warning
    if merchant_id:
        raise BadRequest(f"A loja {merchant_id} está fechada (status UNAVAILABLE)")
    raise BadRequest("Todas as lojas estão fechadas (status UNAVAILABLE): reabra ao menos uma")


async def create_batch(
    context: Context,
    session: AsyncSession,
    merchant_id: str | None,
    *,
    quantity: int,
    order_type: str | None,
    delivered_by: str,
    payment: str,
) -> tuple[list[Order], str | None]:
    """Gera os pedidos de uma loja lendo o cardápio uma única vez. Devolve também o aviso."""
    merchant, menu, warning = await open_store(context, session, merchant_id)
    created = [
        await _create(
            context,
            session,
            merchant,
            menu,
            order_type=order_type or _random_type(menu),
            delivered_by=delivered_by,
            payment=payment,
        )
        for _ in range(quantity)
    ]
    return created, warning


def _random_type(menu: dict[str, Any]) -> str:
    if offered := catalog.offered_types(menu):
        return random.choice(offered)
    raise BadRequest("O cardápio não tem nenhum serviço disponível")


async def _next_display_id(session: AsyncSession, merchant_id: str) -> str:
    # Incremento no próprio banco: pedidos simultâneos não repetem o número.
    query = (
        update(Merchant)
        .where(Merchant.id == merchant_id)
        .values(order_count=Merchant.order_count + 1)
        .returning(Merchant.order_count)
    )
    return f"{await session.scalar(query):04d}"


async def _create(
    context: Context,
    session: AsyncSession,
    merchant: Merchant,
    menu: dict[str, Any],
    *,
    order_type: str,
    delivered_by: str,
    payment: str,
) -> Order:
    payload = order_factory.build_order(
        menu,
        merchant_id=merchant.id,
        order_type=order_type,
        display_id=await _next_display_id(session, merchant.id),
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
    return order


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

    `request` é o corpo recebido; o do Software Service é guardado para consulta no status.
    """
    outcome = state_machine.apply(
        action,
        status=order.status,
        order=order.payload,
        cancel_pending=order.cancel_pending,
        cancel_denied=order.cancel_denied,
    )
    metadata = _metadata(order, action, outcome.event_type, request)
    if origin == "SS" and request:
        session.add(ReceivedBody(order_id=order.id, action=action, body=request))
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
