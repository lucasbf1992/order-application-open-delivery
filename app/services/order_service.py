"""Consulta e ações do pedido: aplica a máquina de estados e publica o evento."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequest, NotFound
from app.models import Order, ReceivedBody
from app.repositories.orders import OrderRepository
from app.services import state_machine
from app.services.event_service import EventService


class OrderService:
    def __init__(self, session: AsyncSession, events: EventService) -> None:
        self._session = session
        self._events = events
        self._orders = OrderRepository(session)

    async def get(self, order_id: str) -> Order:
        if order := await self._orders.get(order_id):
            return order
        raise NotFound("Pedido não encontrado")

    async def find(self, reference: str | None) -> Order:
        """Busca usada pelo simulador: UUID ou displayId."""
        if not reference:
            raise BadRequest("Informe PEDIDO=<uuid ou displayId>")
        found = await self._orders.matching(reference)
        if not found:
            raise NotFound(f"Pedido {reference} não encontrado")
        if len(found) > 1:
            raise BadRequest(f"displayId {reference} corresponde a mais de um pedido: use o UUID")
        return found[0]

    async def act(
        self,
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
            self._orders.add_received(ReceivedBody(order_id=order.id, action=action, body=request))
        if action == "requestCancellation":
            order.cancel_request = request
        elif action == "appCancelRequest":
            order.cancel_request = metadata
        order.status = outcome.status
        order.cancel_pending = outcome.cancel_pending
        order.cancel_denied = outcome.cancel_denied
        await self._events.publish(order, outcome.event_type, origin=origin, metadata=metadata)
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
