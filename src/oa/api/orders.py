from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel

from oa.api.deps import Ctx, ExistingOrder, RequiresToken, Session
from oa.context import Context
from oa.models import Order
from oa.schemas import OrderConfirmed, OrderDispatched, RequestCancelled, RequestDenied
from oa.services import orders

router = APIRouter(prefix="/v1/orders/{order_id}", tags=["orders"], dependencies=[RequiresToken])


async def _act(
    context: Context,
    session: Session,
    order: Order,
    action: str,
    body: BaseModel | None = None,
    status_code: int = 202,
) -> Response:
    request = body.model_dump(mode="json", exclude_none=True) if body else None
    await orders.act(context, session, order, action, origin="SS", request=request)
    return Response(status_code=status_code)


@router.get("")
async def details(order: ExistingOrder) -> dict[str, Any]:
    return order.payload


@router.post("/confirm", status_code=202)
async def confirm(
    order: ExistingOrder,
    context: Ctx,
    session: Session,
    body: OrderConfirmed | None = None,
) -> Response:
    return await _act(context, session, order, "confirm", body)


@router.post("/preparing", status_code=202)
async def preparing(order: ExistingOrder, context: Ctx, session: Session) -> Response:
    return await _act(context, session, order, "preparing")


@router.post("/readyForPickup", status_code=202)
async def ready_for_pickup(order: ExistingOrder, context: Ctx, session: Session) -> Response:
    return await _act(context, session, order, "readyForPickup")


@router.post("/pickedUp", status_code=202)
async def picked_up(order: ExistingOrder, context: Ctx, session: Session) -> Response:
    return await _act(context, session, order, "pickedUp")


@router.post("/dispatch", status_code=202)
async def dispatch(
    order: ExistingOrder,
    context: Ctx,
    session: Session,
    body: OrderDispatched | None = None,
) -> Response:
    return await _act(context, session, order, "dispatch", body)


@router.post("/delivered", status_code=202)
async def delivered(order: ExistingOrder, context: Ctx, session: Session) -> Response:
    return await _act(context, session, order, "delivered")


@router.post("/requestCancellation", status_code=202)
async def request_cancellation(
    order: ExistingOrder,
    body: RequestCancelled,
    context: Ctx,
    session: Session,
) -> Response:
    return await _act(context, session, order, "requestCancellation", body)


@router.post("/acceptCancellation", status_code=204)
async def accept_cancellation(order: ExistingOrder, context: Ctx, session: Session) -> Response:
    return await _act(context, session, order, "acceptCancellation", status_code=204)


@router.post("/denyCancellation", status_code=204)
async def deny_cancellation(
    order: ExistingOrder,
    body: RequestDenied,
    context: Ctx,
    session: Session,
) -> Response:
    return await _act(context, session, order, "denyCancellation", body, status_code=204)
