from typing import Any, Literal

from pydantic import BaseModel, HttpUrl, model_validator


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
