from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, ReceivedBody


class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, order_id: str) -> Order | None:
        return await self._session.get(Order, order_id)

    async def get_one(self, order_id: str) -> Order:
        return await self._session.get_one(Order, order_id)

    async def matching(self, reference: str) -> list[Order]:
        """Pedidos com esse UUID ou displayId (no máximo dois, para detectar ambiguidade)."""
        query = select(Order).where(or_(Order.id == reference, Order.display_id == reference))
        return list(await self._session.scalars(query.limit(2)))

    async def recent(self, limit: int) -> list[Order]:
        query = select(Order).order_by(Order.created_at.desc()).limit(limit)
        return list(await self._session.scalars(query))

    async def ids_with_status(self, statuses: tuple[str, ...]) -> list[str]:
        return list(await self._session.scalars(select(Order.id).where(Order.status.in_(statuses))))

    async def received_of(self, order_id: str) -> list[ReceivedBody]:
        query = select(ReceivedBody).where(ReceivedBody.order_id == order_id)
        return list(await self._session.scalars(query.order_by(ReceivedBody.id)))

    def add(self, order: Order) -> None:
        self._session.add(order)

    def add_received(self, received: ReceivedBody) -> None:
        self._session.add(received)
