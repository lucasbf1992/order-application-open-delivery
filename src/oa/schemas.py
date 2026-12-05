"""Corpos recebidos pela API, conforme a spec 1.7.1."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, HttpUrl, model_validator

EventType = Literal[
    "CREATED",
    "CONFIRMED",
    "PREPARATION_REQUESTED",
    "PREPARING",
    "DISPATCHED",
    "READY_FOR_PICKUP",
    "PICKUP_AREA_ASSIGNED",
    "PICKED_UP",
    "DELIVERED",
    "CONCLUDED",
    "CANCELLATION_REQUESTED",
    "CANCELLATION_REQUEST_DENIED",
    "CANCELLED",
    "ORDER_CANCELLATION_REQUEST",
    "CANCELLED_DENIED",
]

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


class GetMerchantURL(BaseModel):
    baseURL: HttpUrl
    apiKey: str | None = None


class MerchantAPIInfo(BaseModel):
    getMerchantURL: GetMerchantURL | None = None
    ordersWebhookURL: HttpUrl | None = None


class MerchantUpdate(BaseModel):
    merchantStatus: Literal["AVAILABLE", "UNAVAILABLE"] | None = None
    entityType: str | None = None
    updatedObjects: list[dict[str, Any]] | None = None

    @model_validator(mode="after")
    def partial_update_is_complete(self) -> MerchantUpdate:
        if bool(self.entityType) != bool(self.updatedObjects):
            raise ValueError("entityType e updatedObjects devem ser enviados juntos")
        return self


class AckEvent(BaseModel):
    id: UUID
    orderId: UUID
    eventType: EventType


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
