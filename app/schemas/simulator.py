"""Corpos do simulador (`/sim`, fora da spec)."""

from typing import Literal

from pydantic import BaseModel, Field


class NewMerchant(BaseModel):
    merchantId: str | None = None
    name: str | None = None
    getMerchantURL: str | None = None
    apiKey: str | None = None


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
