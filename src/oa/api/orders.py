from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel

from oa.api.deps import Authenticated, Ctx, Session
from oa.context import Context
from oa.models import Merchant
from oa.schemas import OrderConfirmed, OrderDispatched, RequestCancelled, RequestDenied
from oa.services import orders

router = APIRouter(prefix="/v1/orders/{order_id}", tags=["orders"])


async def _act(
    context: Context,
    session: Session,
    merchant: Merchant,
    order_id: str,
    action: str,
    body: BaseModel | None = None,
    status_code: int = 202,
) -> Response:
    order = await orders.get(session, order_id, merchant.id)
    request = body.model_dump(mode="json", exclude_none=True) if body else None
    await orders.act(context, session, order, action, origin="SS", request=request)
    return Response(status_code=status_code)


@router.get("")
async def details(order_id: str, merchant: Authenticated, session: Session) -> dict[str, Any]:
    return (await orders.get(session, order_id, merchant.id)).payload


@router.post("/confirm", status_code=202)
async def confirm(
    order_id: str,
    merchant: Authenticated,
    context: Ctx,
    session: Session,
    body: OrderConfirmed | None = None,
) -> Response:
    return await _act(context, session, merchant, order_id, "confirm", body)


@router.post("/preparing", status_code=202)
async def preparing(
    order_id: str, merchant: Authenticated, context: Ctx, session: Session
) -> Response:
    return await _act(context, session, merchant, order_id, "preparing")


@router.post("/readyForPickup", status_code=202)
async def ready_for_pickup(
    order_id: str, merchant: Authenticated, context: Ctx, session: Session
) -> Response:
    return await _act(context, session, merchant, order_id, "readyForPickup")


@router.post("/pickedUp", status_code=202)
async def picked_up(
    order_id: str, merchant: Authenticated, context: Ctx, session: Session
) -> Response:
    return await _act(context, session, merchant, order_id, "pickedUp")


@router.post("/dispatch", status_code=202)
async def dispatch(
    order_id: str,
    merchant: Authenticated,
    context: Ctx,
    session: Session,
    body: OrderDispatched | None = None,
) -> Response:
    return await _act(context, session, merchant, order_id, "dispatch", body)


@router.post("/delivered", status_code=202)
async def delivered(
    order_id: str, merchant: Authenticated, context: Ctx, session: Session
) -> Response:
    return await _act(context, session, merchant, order_id, "delivered")


@router.post("/requestCancellation", status_code=202)
async def request_cancellation(
    order_id: str,
    body: RequestCancelled,
    merchant: Authenticated,
    context: Ctx,
    session: Session,
) -> Response:
    return await _act(context, session, merchant, order_id, "requestCancellation", body)


@router.post("/acceptCancellation", status_code=204)
async def accept_cancellation(
    order_id: str, merchant: Authenticated, context: Ctx, session: Session
) -> Response:
    return await _act(context, session, merchant, order_id, "acceptCancellation", status_code=204)


@router.post("/denyCancellation", status_code=204)
async def deny_cancellation(
    order_id: str,
    body: RequestDenied,
    merchant: Authenticated,
    context: Ctx,
    session: Session,
) -> Response:
    return await _act(
        context, session, merchant, order_id, "denyCancellation", body, status_code=204
    )
