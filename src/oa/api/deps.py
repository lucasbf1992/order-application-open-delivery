from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from oa.api.network import guard_default_secret
from oa.context import Context, get_context
from oa.db import get_session
from oa.errors import Unauthorized
from oa.models import Merchant, Order
from oa.services import merchants, orders, tokens

_bearer = HTTPBearer(auto_error=False)

Session = Annotated[AsyncSession, Depends(get_session)]
Ctx = Annotated[Context, Depends(get_context)]


def allowed_origin(request: Request, context: Ctx) -> None:
    guard_default_secret(request, context)


AllowedOrigin = Depends(allowed_origin)


async def authenticated(
    _origin: Annotated[None, AllowedOrigin],
    context: Ctx,
    session: Session,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    if credentials is None:
        raise Unauthorized("Token ausente")
    await tokens.verify(session, context.token_key, credentials.credentials)


RequiresToken = Depends(authenticated)


async def known_merchant(
    request: Request, session: Session, merchantId: Annotated[str, Query()]
) -> Merchant:
    merchant = await merchants.get(session, merchantId)
    request.state.merchant_id = merchant.id
    return merchant


KnownMerchant = Annotated[Merchant, Depends(known_merchant)]


async def existing_order(request: Request, session: Session, order_id: str) -> Order:
    order = await orders.get(session, order_id)
    request.state.merchant_id = order.merchant_id
    return order


ExistingOrder = Annotated[Order, Depends(existing_order)]
