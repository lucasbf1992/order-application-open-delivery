from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

CancelCode = Literal[
    "SYSTEMIC_ISSUES",
    "DUPLICATE_APPLICATION",
    "UNAVAILABLE_ITEM",
    "RESTAURANT_WITHOUT_DELIVERY_PERSON",
    "OUTDATED_MENU",
    "ORDER_OUTSIDE_THE_DELIVERY_AREA",
    "BLOCKED_CUSTOMER",
    "OUTSIDE_DELIVERY_HOURS",
    "INTERNAL_DIFFICULTIES_OF_THE_RESTAURANT",
    "RISK_AREA",
    "DELIVERY_PROBLEM",
]


class OrderConfirmed(BaseModel):
    createdAt: datetime
    orderExternalCode: str
    reason: str | None = None
    preparationTime: int | None = None


class OrderDispatched(BaseModel):
    model_config = ConfigDict(extra="allow")

    deliveryTrackingInfo: dict[str, Any] | None = None


class RequestCancelled(BaseModel):
    reason: str
    code: CancelCode
    mode: Literal["AUTO", "MANUAL"]
    outOfStockItems: list[UUID] | None = None
    invalidItems: list[UUID] | None = None


class RequestDenied(BaseModel):
    reason: str
    code: Literal["DISH_ALREADY_DONE", "OUT_FOR_DELIVERY"]
