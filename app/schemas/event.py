from typing import Literal
from uuid import UUID

from pydantic import BaseModel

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


class AckEvent(BaseModel):
    id: UUID
    orderId: UUID
    eventType: EventType
