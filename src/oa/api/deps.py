from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from oa.context import Context, get_context
from oa.db import get_session
from oa.errors import Forbidden, Unauthorized
from oa.models import Merchant
from oa.services import tokens

_bearer = HTTPBearer(auto_error=False)

Session = Annotated[AsyncSession, Depends(get_session)]
Ctx = Annotated[Context, Depends(get_context)]


async def authenticated(
    request: Request,
    session: Session,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Merchant:
    if credentials is None:
        raise Unauthorized("Token ausente")
    merchant = await tokens.merchant_for(session, credentials.credentials)
    request.state.merchant_id = merchant.id
    return merchant


Authenticated = Annotated[Merchant, Depends(authenticated)]


def own_merchant(merchant: Authenticated, merchantId: Annotated[str, Query()]) -> Merchant:
    if merchantId != merchant.id:
        raise Forbidden("O token não dá acesso a este merchant")
    return merchant


OwnMerchant = Annotated[Merchant, Depends(own_merchant)]
