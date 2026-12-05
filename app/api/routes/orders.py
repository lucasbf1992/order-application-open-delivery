from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.deps import ExistingOrder, OrdersDep, RequiresToken
from app.models import Order
from app.schemas.order import OrderConfirmed, OrderDispatched, RequestCancelled, RequestDenied

router = APIRouter(prefix="/v1/orders/{order_id}", tags=["orders"], dependencies=[RequiresToken])


async def _act(
    orders: OrdersDep,
    order: Order,
    action: str,
    body: BaseModel | None = None,
    status_code: int = 202,
) -> Response:
    request = body.model_dump(mode="json", exclude_none=True) if body else None
    await orders.act(order, action, origin="SS", request=request)
    return Response(status_code=status_code)


@router.get("")
async def details(order: ExistingOrder) -> dict[str, Any]:
    return order.payload


@router.post("/confirm", status_code=202)
async def confirm(
    order: ExistingOrder, orders: OrdersDep, body: OrderConfirmed | None = None
) -> Response:
    return await _act(orders, order, "confirm", body)


@router.post("/preparing", status_code=202)
async def preparing(order: ExistingOrder, orders: OrdersDep) -> Response:
    return await _act(orders, order, "preparing")


@router.post("/readyForPickup", status_code=202)
async def ready_for_pickup(order: ExistingOrder, orders: OrdersDep) -> Response:
    return await _act(orders, order, "readyForPickup")


@router.post("/pickedUp", status_code=202)
async def picked_up(order: ExistingOrder, orders: OrdersDep) -> Response:
    return await _act(orders, order, "pickedUp")


@router.post("/dispatch", status_code=202)
async def dispatch(
    order: ExistingOrder, orders: OrdersDep, body: OrderDispatched | None = None
) -> Response:
    return await _act(orders, order, "dispatch", body)


@router.post("/delivered", status_code=202)
async def delivered(order: ExistingOrder, orders: OrdersDep) -> Response:
    return await _act(orders, order, "delivered")


@router.post("/requestCancellation", status_code=202)
async def request_cancellation(
    order: ExistingOrder, body: RequestCancelled, orders: OrdersDep
) -> Response:
    return await _act(orders, order, "requestCancellation", body)


@router.post("/acceptCancellation", status_code=204)
async def accept_cancellation(order: ExistingOrder, orders: OrdersDep) -> Response:
    return await _act(orders, order, "acceptCancellation", status_code=204)


@router.post("/denyCancellation", status_code=204)
async def deny_cancellation(
    order: ExistingOrder, body: RequestDenied, orders: OrdersDep
) -> Response:
    return await _act(orders, order, "denyCancellation", body, status_code=204)
