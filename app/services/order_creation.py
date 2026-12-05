"""Geração de pedidos de teste a partir do cardápio da loja (H3, H12)."""

import json
import random
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import spec
from app.core.config import Settings
from app.core.errors import BadRequest
from app.models import Merchant, Order
from app.repositories.merchants import MerchantRepository
from app.repositories.orders import OrderRepository
from app.services import catalog, order_factory
from app.services.event_service import EventService
from app.services.menu_service import MenuService, expired
from app.services.merchant_service import MerchantService

EXAMPLE_WARNING = "Sem cardápio válido do merchant: pedido gerado com o cardápio de exemplo"
STALE_WARNING = "A releitura do cardápio falhou: usando o último cardápio válido"


class OrderCreation:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        app_id: str,
        events: EventService,
        menus: MenuService,
        stores: MerchantService,
    ) -> None:
        self._session = session
        self._settings = settings
        self._app_id = app_id
        self._events = events
        self._menus = menus
        self._stores = stores
        self._merchants = MerchantRepository(session)
        self._orders = OrderRepository(session)

    async def open_store(
        self, merchant_id: str | None
    ) -> tuple[Merchant, dict[str, Any], str | None]:
        """Loja aberta que recebe os pedidos (a indicada ou uma sorteada), o cardápio e o aviso."""
        for merchant in await self._stores.candidates(merchant_id):
            # A releitura de um cardápio vencido pode fechar a loja: então tenta a próxima.
            menu, warning = await self.load_menu(merchant)
            if merchant.status == "AVAILABLE":
                return merchant, menu, warning
        if merchant_id:
            raise BadRequest(f"A loja {merchant_id} está fechada (status UNAVAILABLE)")
        raise BadRequest("Todas as lojas estão fechadas (status UNAVAILABLE): reabra ao menos uma")

    async def create_batch(
        self,
        merchant_id: str | None,
        *,
        quantity: int,
        order_type: str | None,
        delivered_by: str,
        payment: str,
    ) -> tuple[list[Order], str | None]:
        """Gera os pedidos de uma loja lendo o cardápio uma única vez. Devolve também o aviso."""
        merchant, menu, warning = await self.open_store(merchant_id)
        created = [
            await self._create(
                merchant,
                menu,
                order_type=order_type or _random_type(menu),
                delivered_by=delivered_by,
                payment=payment,
            )
            for _ in range(quantity)
        ]
        return created, warning

    async def load_menu(self, merchant: Merchant) -> tuple[dict[str, Any], str | None]:
        """Cardápio para gerar pedidos e o aviso, se não for o atual do merchant."""
        read = await self._merchants.current_menu(merchant.id)
        # Libera a conexão: a releitura usa outra, e o pool é limitado.
        await self._session.commit()
        warning = None
        if merchant.get_merchant_url and (read is None or expired(read)):
            latest = await self._menus.read(merchant.id)
            await self._session.refresh(merchant)
            if latest.status == "SUCCESS":
                read = await self._merchants.current_menu(merchant.id)
            elif read:
                warning = STALE_WARNING
        if read:
            return read.payload, warning
        return _example_menu(), EXAMPLE_WARNING

    async def _create(
        self,
        merchant: Merchant,
        menu: dict[str, Any],
        *,
        order_type: str,
        delivered_by: str,
        payment: str,
    ) -> Order:
        payload = order_factory.build_order(
            menu,
            merchant_id=merchant.id,
            order_type=order_type,
            display_id=await self._merchants.next_display_id(merchant.id),
            app_id=self._app_id,
            delivered_by=delivered_by,
            payment=payment,
            delivery_fee=self._settings.taxa_entrega,
        )
        spec.check("Order", payload)
        order = Order(
            id=payload["id"],
            merchant_id=merchant.id,
            display_id=payload["displayId"],
            type=order_type,
            status="CREATED",
            payload=payload,
        )
        self._orders.add(order)
        await self._session.flush()
        await self._events.publish(order, "CREATED", origin="APP")
        return order


def _random_type(menu: dict[str, Any]) -> str:
    if offered := catalog.offered_types(menu):
        return random.choice(offered)
    raise BadRequest("O cardápio não tem nenhum serviço disponível")


def _example_menu() -> dict[str, Any]:
    return json.loads(order_factory.EXAMPLE_PATH.read_text(encoding="utf-8"))
