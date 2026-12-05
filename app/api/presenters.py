"""Formato das respostas HTTP a partir dos modelos. Sem regra de negócio."""

from typing import Any

from app.models import Merchant, Order


def api_info(merchant: Merchant) -> dict[str, Any]:
    info: dict[str, Any] = {"orderingAppMerchantId": merchant.ordering_app_merchant_id}
    if merchant.get_merchant_url:
        info["getMerchantURL"] = {"baseURL": merchant.get_merchant_url}
        if merchant.api_key:
            info["getMerchantURL"]["apiKey"] = merchant.api_key
    return info


def order_summary(order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "merchantId": order.merchant_id,
        "displayId": order.display_id,
        "type": order.type,
        "status": order.status,
        "lastEvent": order.payload["lastEvent"],
        "cancelPending": order.cancel_pending,
        "total": order.payload["total"]["orderAmount"]["value"],
    }
