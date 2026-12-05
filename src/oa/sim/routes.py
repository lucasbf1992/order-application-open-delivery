"""Simulador (fora da spec): o que o cliente do app faria. Só aceita chamadas locais."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from oa.api.deps import Ctx, Session
from oa.errors import Forbidden
from oa.models import Event, Merchant, Order, ReceivedBody, WebhookDelivery
from oa.services import merchants, orders


def local_only(request: Request) -> None:
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise Forbidden("O simulador só aceita chamadas desta máquina")


router = APIRouter(
    prefix="/sim", tags=["Simulador – fora da spec"], dependencies=[Depends(local_only)]
)


class NewMerchant(BaseModel):
    merchantId: str | None = None
    name: str | None = None
    getMerchantURL: str | None = None
    apiKey: str | None = None
    ordersWebhookURL: str | None = None


class MerchantRef(BaseModel):
    merchantId: str | None = None


class NewOrders(MerchantRef):
    quantity: int = Field(1, ge=1, le=500)
    type: Literal["DELIVERY", "TAKEOUT", "INDOOR"] | None = None
    deliveredBy: Literal["MERCHANT", "MARKETPLACE"] = "MERCHANT"
    payment: Literal["CREDIT", "CASH", "PIX"] = "CREDIT"


class AppAction(BaseModel):
    order: str | None = None
    reason: str = "Cancelamento negado pelo app"
    code: Literal["DISH_ALREADY_DONE", "OUT_FOR_DELIVERY"] = "DISH_ALREADY_DONE"


ACTIONS = {
    "concluir": "conclude",
    "entregue": "appDelivered",
    "cancelar-handshake": "appCancelRequest",
    "cancelar-direto": "appCancel",
    "aceitar-cancelamento": "appAcceptCancellation",
    "negar-cancelamento": "appDenyCancellation",
}


@router.post("/merchants", status_code=201)
async def new_merchant(body: NewMerchant, context: Ctx, session: Session) -> dict[str, str]:
    merchant = await merchants.create(
        session,
        merchant_id=body.merchantId,
        name=body.name,
        get_merchant_url=body.getMerchantURL,
        api_key=body.apiKey or context.settings.merchant_api_key,
        orders_webhook_url=body.ordersWebhookURL,
    )
    return {
        "merchantId": merchant.id,
        "clientId": merchant.client_id,
        "clientSecret": merchant.client_secret,
        "X-App-Id": context.app_id,
    }


@router.post("/cardapio")
async def read_menu(body: MerchantRef, context: Ctx, session: Session) -> dict[str, Any]:
    merchant = await merchants.find(session, body.merchantId)
    await merchants.read_menu(
        context.sessions, context.client, merchant.id, context.settings.merchant_timeout
    )
    return await merchants.status(session, merchant.id)


@router.post("/pedidos", status_code=201)
async def new_orders(body: NewOrders, context: Ctx, session: Session) -> dict[str, Any]:
    merchant = await merchants.find(session, body.merchantId)
    created, warning = await orders.create_batch(
        context,
        session,
        merchant,
        quantity=body.quantity,
        order_type=body.type,
        delivered_by=body.deliveredBy,
        payment=body.payment,
    )
    return {
        "orders": [_summary(order) for order in created],
        "warnings": [warning] if warning else [],
    }


@router.post("/acoes/{name}")
async def app_action(
    name: Literal[tuple(ACTIONS)], body: AppAction, context: Ctx, session: Session
) -> dict[str, Any]:
    order = await orders.find(session, body.order)
    denial = {"reason": body.reason, "code": body.code} if name == "negar-cancelamento" else None
    event = await orders.act(context, session, order, ACTIONS[name], origin="APP", request=denial)
    return {"event": event, "order": _summary(order)}


@router.get("/status")
async def status(session: Session, order: str | None = None) -> dict[str, Any]:
    if order:
        found = await orders.find(session, order)
        return {
            "orders": [_summary(found)],
            "events": await _history(session, found.id),
            "received": await _received(session, found.id),
        }
    recent = await session.scalars(select(Order).order_by(Order.created_at.desc()).limit(50))
    known = await session.scalars(select(Merchant))
    return {
        "merchants": [{"merchantId": m.id, "name": m.name, "status": m.status} for m in known],
        "orders": [_summary(item) for item in recent],
    }


def _summary(order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "displayId": order.display_id,
        "type": order.type,
        "status": order.status,
        "lastEvent": order.payload["lastEvent"],
        "cancelPending": order.cancel_pending,
        "total": order.payload["total"]["orderAmount"]["value"],
    }


async def _received(session: Session, order_id: str) -> list[dict[str, Any]]:
    query = select(ReceivedBody).where(ReceivedBody.order_id == order_id).order_by(ReceivedBody.id)
    return [
        {"action": item.action, "receivedAt": item.received_at, "body": item.body}
        for item in await session.scalars(query)
    ]


async def _history(session: Session, order_id: str) -> list[dict[str, Any]]:
    found = await session.scalars(
        select(Event).where(Event.order_id == order_id).order_by(Event.seq)
    )
    history = []
    for event in found:
        query = select(WebhookDelivery).where(WebhookDelivery.event_id == event.event_id)
        deliveries = await session.scalars(query.order_by(WebhookDelivery.id))
        history.append(
            {
                "eventType": event.event_type,
                "createdAt": event.created_at,
                "origin": event.origin,
                "ackedAt": event.acked_at,
                "webhook": [
                    {"attempt": d.attempt, "result": d.status_code or d.error} for d in deliveries
                ],
            }
        )
    return history
