from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WebhookDelivery


class WebhookRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add_delivery(self, delivery: WebhookDelivery) -> None:
        self._session.add(delivery)

    async def deliveries_of(self, event_id: str) -> list[WebhookDelivery]:
        query = select(WebhookDelivery).where(WebhookDelivery.event_id == event_id)
        return list(await self._session.scalars(query.order_by(WebhookDelivery.id)))
