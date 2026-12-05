"""Simulador (fora da spec): o que o cliente do app faria. Só aceita chamadas locais."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request

from app.api.deps import (
    AppIdDep,
    CreationDep,
    MenusDep,
    MerchantsDep,
    OrdersDep,
    SettingsDep,
    SimulatorDep,
)
from app.api.network import require_local
from app.api.presenters import order_summary
from app.schemas.simulator import AppAction, MerchantRef, NewMerchant, NewOrders


def local_only(request: Request) -> None:
    require_local(request, "O simulador só aceita chamadas desta máquina")


router = APIRouter(
    prefix="/sim", tags=["Simulador – fora da spec"], dependencies=[Depends(local_only)]
)

ACTIONS = {
    "concluir": "conclude",
    "entregue": "appDelivered",
    "cancelar-handshake": "appCancelRequest",
    "cancelar-direto": "appCancel",
    "aceitar-cancelamento": "appAcceptCancellation",
    "negar-cancelamento": "appDenyCancellation",
}


@router.post("/merchants", status_code=201)
async def new_merchant(
    body: NewMerchant, settings: SettingsDep, app_id: AppIdDep, stores: MerchantsDep
) -> dict[str, str]:
    merchant = await stores.create(
        merchant_id=body.merchantId,
        name=body.name,
        get_merchant_url=body.getMerchantURL,
        api_key=body.apiKey or settings.merchant_api_key,
    )
    return {"merchantId": merchant.id, "X-App-Id": app_id}


@router.post("/cardapio")
async def read_menu(body: MerchantRef, stores: MerchantsDep, menus: MenusDep) -> dict[str, Any]:
    merchant = await stores.find(body.merchantId)
    await menus.read(merchant.id)
    return await stores.status(merchant.id)


@router.post("/pedidos", status_code=201)
async def new_orders(body: NewOrders, creation: CreationDep) -> dict[str, Any]:
    created, warning = await creation.create_batch(
        body.merchantId,
        quantity=body.quantity,
        order_type=body.type,
        delivered_by=body.deliveredBy,
        payment=body.payment,
    )
    return {
        "merchant": {
            "merchantId": created[0].merchant_id,
            "name": created[0].payload["merchant"]["name"],
        },
        "orders": [order_summary(order) for order in created],
        "warnings": [warning] if warning else [],
    }


@router.post("/acoes/{name}")
async def app_action(
    name: Literal[tuple(ACTIONS)], body: AppAction, orders: OrdersDep
) -> dict[str, Any]:
    order = await orders.find(body.order)
    denial = {"reason": body.reason, "code": body.code} if name == "negar-cancelamento" else None
    event = await orders.act(order, ACTIONS[name], origin="APP", request=denial)
    return {"event": event, "order": order_summary(order)}


@router.get("/status")
async def status(
    orders: OrdersDep, simulator: SimulatorDep, order: str | None = None
) -> dict[str, Any]:
    if order:
        found = await orders.find(order)
        return {
            "orders": [order_summary(found)],
            "events": await simulator.history(found.id),
            "received": await simulator.received(found.id),
        }
    known = await simulator.merchants()
    recent = await simulator.recent_orders()
    return {
        "merchants": [{"merchantId": m.id, "name": m.name, "status": m.status} for m in known],
        "orders": [order_summary(item) for item in recent],
    }
