import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from oa import spec
from oa.clock import timestamp
from oa.models import Event, Order
from oa.schemas import AckEvent

POLLING_LIMIT = 1000
_WITH_METADATA = {
    "CONFIRMED",
    "ORDER_CANCELLATION_REQUEST",
    "CANCELLATION_REQUESTED",
    "CANCELLATION_REQUEST_DENIED",
    "CANCELLED",
    "CANCELLED_DENIED",
}


def add(
    session: AsyncSession,
    order: Order,
    event_type: str,
    *,
    origin: str,
    app_id: str,
    base_url: str,
    metadata: dict[str, str] | None = None,
) -> Event:
    """Cria o evento e atualiza o lastEvent do pedido; quem chama faz o commit."""
    payload: dict[str, Any] = {
        "eventId": str(uuid.uuid4()),
        "eventType": event_type,
        "orderId": order.id,
        "orderURL": f"{base_url.rstrip('/')}/v1/orders/{order.id}",
        "createdAt": timestamp(),
        "sourceAppId": app_id,
    }
    if event_type in _WITH_METADATA:
        payload["metadata"] = metadata or {}
    spec.check("Event", payload)
    order.payload = {**order.payload, "lastEvent": event_type}
    event = Event(
        event_id=payload["eventId"],
        order_id=order.id,
        merchant_id=order.merchant_id,
        event_type=event_type,
        created_at=payload["createdAt"],
        origin=origin,
        payload=payload,
    )
    session.add(event)
    return event


async def poll(
    session: AsyncSession, merchant_ids: set[str], types: set[str]
) -> list[dict[str, Any]]:
    """Eventos sem ack de todas as lojas, ou só das pedidas em `merchant_ids`."""
    pending = [Event.acked_at.is_(None)]
    if merchant_ids:
        pending.append(Event.merchant_id.in_(merchant_ids))
    query = select(Event).where(*pending)
    if types:
        # A5: a spec manda confirmar automaticamente os tipos não pedidos.
        await session.execute(
            update(Event)
            .where(*pending, Event.event_type.not_in(types))
            .values(acked_at=timestamp())
        )
        await session.commit()
        query = query.where(Event.event_type.in_(types))
    found = await session.scalars(query.order_by(Event.seq).limit(POLLING_LIMIT))
    return [event.payload for event in found]


async def acknowledge(session: AsyncSession, acks: list[AckEvent]) -> int:
    """Marca os eventos como confirmados e devolve quantos ids foram ignorados (A9)."""
    ids = {str(ack.id) for ack in acks}
    acked = Event.event_id.in_(ids)
    known = len(list(await session.scalars(select(Event.seq).where(acked))))
    await session.execute(
        update(Event).where(acked, Event.acked_at.is_(None)).values(acked_at=timestamp())
    )
    await session.commit()
    return len(ids) - known
