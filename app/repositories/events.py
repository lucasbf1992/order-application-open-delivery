from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import timestamp
from app.models import Event


class EventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, event: Event) -> None:
        self._session.add(event)

    async def pending(self, merchant_ids: set[str], types: set[str], limit: int) -> list[Event]:
        """Eventos sem ack, de todas as lojas ou só das pedidas, na ordem de criação."""
        query = select(Event).where(*_pending(merchant_ids))
        if types:
            query = query.where(Event.event_type.in_(types))
        return list(await self._session.scalars(query.order_by(Event.seq).limit(limit)))

    async def ack_other_types(self, merchant_ids: set[str], types: set[str]) -> None:
        # A5: a spec manda confirmar automaticamente os tipos não pedidos.
        await self._session.execute(
            update(Event)
            .where(*_pending(merchant_ids), Event.event_type.not_in(types))
            .values(acked_at=timestamp())
        )

    async def known_count(self, ids: set[str]) -> int:
        found = await self._session.scalars(select(Event.seq).where(Event.event_id.in_(ids)))
        return len(list(found))

    async def mark_acked(self, ids: set[str]) -> None:
        await self._session.execute(
            update(Event)
            .where(Event.event_id.in_(ids), Event.acked_at.is_(None))
            .values(acked_at=timestamp())
        )

    async def of_order(self, order_id: str) -> list[Event]:
        query = select(Event).where(Event.order_id == order_id).order_by(Event.seq)
        return list(await self._session.scalars(query))


def _pending(merchant_ids: set[str]) -> list[object]:
    conditions: list[object] = [Event.acked_at.is_(None)]
    if merchant_ids:
        conditions.append(Event.merchant_id.in_(merchant_ids))
    return conditions
