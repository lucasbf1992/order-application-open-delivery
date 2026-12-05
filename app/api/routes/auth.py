from typing import Annotated, Any

from fastapi import APIRouter, Form

from app.api.deps import AllowedOrigin, AuthDep, SettingsDep
from app.core import spec

router = APIRouter(tags=["authentication"], dependencies=[AllowedOrigin])


@router.post("/oauth/token")
async def token(
    auth: AuthDep,
    settings: SettingsDep,
    client_id: Annotated[str, Form()] = "",
    client_secret: Annotated[str, Form()] = "",
    grant_type: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    access_token = await auth.issue(client_id, client_secret, grant_type)
    response = {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.token_ttl,
    }
    spec.check("TokenResponse", response)
    return response
