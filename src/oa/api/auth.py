from typing import Annotated, Any

from fastapi import APIRouter, Form

from oa import spec
from oa.api.deps import Ctx, Session
from oa.services import tokens

router = APIRouter(tags=["authentication"])


@router.post("/oauth/token")
async def token(
    context: Ctx,
    session: Session,
    client_id: Annotated[str, Form()] = "",
    client_secret: Annotated[str, Form()] = "",
    grant_type: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    ttl = context.settings.token_ttl
    access_token = await tokens.issue(session, client_id, client_secret, grant_type, ttl)
    response = {"access_token": access_token, "token_type": "bearer", "expires_in": ttl}
    spec.check("TokenResponse", response)
    return response
