"""Dependências do FastAPI: cada peça é um `Depends`; serviços montados em cadeia.

Cadeia: sessão → serviço (usa repositórios) → rota. A rota pede só o serviço de que precisa.
Recursos de vida longa (banco, HTTP, webhook) vêm de `app.state`, criados no lifespan.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.network import guard_default_secret
from app.clients.http import HttpClient
from app.core.config import Settings, get_settings
from app.core.database import Sessions
from app.core.errors import Unauthorized
from app.models import Merchant, Order
from app.services.auth_service import AuthService
from app.services.event_service import EventService
from app.services.menu_service import MenuService
from app.services.merchant_service import MerchantService
from app.services.order_creation import OrderCreation
from app.services.order_service import OrderService
from app.services.simulator_service import SimulatorService
from app.services.webhook_service import WebhookService

_bearer = HTTPBearer(auto_error=False)

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_sessions(request: Request) -> Sessions:
    return request.app.state.sessions


SessionsDep = Annotated[Sessions, Depends(get_sessions)]


async def get_session(sessions: SessionsDep) -> AsyncIterator[AsyncSession]:
    async with sessions() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_http(request: Request) -> HttpClient:
    return request.app.state.http


HttpDep = Annotated[HttpClient, Depends(get_http)]


def get_app_id(request: Request) -> str:
    return request.app.state.app_id


AppIdDep = Annotated[str, Depends(get_app_id)]


def get_token_key(request: Request) -> bytes:
    return request.app.state.token_key


TokenKeyDep = Annotated[bytes, Depends(get_token_key)]


def get_webhooks(request: Request) -> WebhookService:
    return request.app.state.webhooks


WebhooksDep = Annotated[WebhookService, Depends(get_webhooks)]


def allowed_origin(request: Request, settings: SettingsDep) -> None:
    guard_default_secret(request, settings)


AllowedOrigin = Depends(allowed_origin)


def get_auth(session: SessionDep, settings: SettingsDep, key: TokenKeyDep) -> AuthService:
    return AuthService(session, settings, key)


AuthDep = Annotated[AuthService, Depends(get_auth)]


async def authenticated(
    _origin: Annotated[None, AllowedOrigin],
    auth: AuthDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    if credentials is None:
        raise Unauthorized("Token ausente")
    await auth.verify(credentials.credentials)


RequiresToken = Depends(authenticated)


def get_menus(sessions: SessionsDep, http: HttpDep, settings: SettingsDep) -> MenuService:
    return MenuService(sessions, http, settings.merchant_timeout)


MenusDep = Annotated[MenuService, Depends(get_menus)]


def get_merchants(session: SessionDep) -> MerchantService:
    return MerchantService(session)


MerchantsDep = Annotated[MerchantService, Depends(get_merchants)]


def get_events(
    session: SessionDep, settings: SettingsDep, app_id: AppIdDep, webhooks: WebhooksDep
) -> EventService:
    return EventService(session, settings, app_id, webhooks)


EventsDep = Annotated[EventService, Depends(get_events)]


def get_orders(session: SessionDep, events: EventsDep) -> OrderService:
    return OrderService(session, events)


OrdersDep = Annotated[OrderService, Depends(get_orders)]


def get_creation(
    session: SessionDep,
    settings: SettingsDep,
    app_id: AppIdDep,
    events: EventsDep,
    menus: MenusDep,
    stores: MerchantsDep,
) -> OrderCreation:
    return OrderCreation(session, settings, app_id, events, menus, stores)


CreationDep = Annotated[OrderCreation, Depends(get_creation)]


def get_simulator(session: SessionDep) -> SimulatorService:
    return SimulatorService(session)


SimulatorDep = Annotated[SimulatorService, Depends(get_simulator)]


async def known_merchant(
    request: Request, stores: MerchantsDep, merchantId: Annotated[str, Query()]
) -> Merchant:
    merchant = await stores.get(merchantId)
    request.state.merchant_id = merchant.id
    return merchant


KnownMerchant = Annotated[Merchant, Depends(known_merchant)]


async def existing_order(request: Request, orders: OrdersDep, order_id: str) -> Order:
    order = await orders.get(order_id)
    request.state.merchant_id = order.merchant_id
    return order


ExistingOrder = Annotated[Order, Depends(existing_order)]
