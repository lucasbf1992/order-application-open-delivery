"""Lojas: cadastro, onboarding, status e atualização (H2, H12)."""

import random
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequest, NotFound
from app.models import Merchant
from app.repositories.merchants import MerchantRepository
from app.schemas.merchant import MerchantAPIInfo, MerchantUpdate


def build_merchant(
    merchant_id: str, name: str | None, get_merchant_url: str | None, api_key: str | None
) -> Merchant:
    if not 36 <= len(merchant_id) <= 100:
        raise BadRequest("merchantId deve ter de 36 a 100 caracteres (regra da spec)")
    if not (merchant_id.isascii() and merchant_id.isprintable()):
        # O id vai no cabeçalho X-App-MerchantId, que não aceita acentos.
        raise BadRequest("merchantId não pode ter acentos nem caracteres especiais fora do ASCII")
    return Merchant(
        id=merchant_id,
        ordering_app_merchant_id=str(uuid.uuid4()),
        name=name or "Merchant de teste",
        get_merchant_url=get_merchant_url,
        api_key=api_key,
    )


class MerchantService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._merchants = MerchantRepository(session)

    async def create(
        self,
        *,
        merchant_id: str | None,
        name: str | None,
        get_merchant_url: str | None,
        api_key: str | None,
    ) -> Merchant:
        merchant = build_merchant(merchant_id or str(uuid.uuid4()), name, get_merchant_url, api_key)
        if await self._merchants.get(merchant.id):
            raise BadRequest(f"Merchant {merchant.id} já existe")
        self._merchants.add(merchant)
        await self._session.commit()
        return merchant

    async def get(self, merchant_id: str) -> Merchant:
        if merchant := await self._merchants.get(merchant_id):
            return merchant
        raise NotFound(f"Merchant {merchant_id} não encontrado")

    async def get_or_create(self, merchant_id: str) -> Merchant:
        if merchant := await self._merchants.get(merchant_id):
            return merchant
        merchant = build_merchant(merchant_id, None, None, None)
        if await self._merchants.add_if_absent(merchant):
            return merchant
        # Outro onboarding da mesma loja chegou primeiro.
        return await self.get(merchant_id)

    async def find(self, merchant_id: str | None, hint: str = "MERCHANT=") -> Merchant:
        """Loja indicada; o id é opcional quando só existe uma."""
        if merchant_id:
            return await self.get(merchant_id)
        found = await self._all()
        if len(found) > 1:
            raise BadRequest(f"Há mais de uma loja: informe {hint}<id>")
        return found[0]

    async def candidates(self, merchant_id: str | None) -> list[Merchant]:
        """Lojas que podem receber pedidos: a indicada, ou as abertas em ordem sorteada."""
        if merchant_id:
            return [await self.get(merchant_id)]
        found = [item for item in await self._all() if item.status == "AVAILABLE"]
        return random.sample(found, len(found))

    async def onboard(self, merchant: Merchant, info: MerchantAPIInfo) -> bool:
        """Grava os dados enviados pelo SS. Devolve True no primeiro cadastro."""
        first = await self._merchants.claim_onboarding(merchant.id)
        if info.getMerchantURL:
            # A7: baseURL é a URL completa do endpoint.
            merchant.get_merchant_url = str(info.getMerchantURL.baseURL)
            merchant.api_key = info.getMerchantURL.apiKey
        # D3: ordersWebhookURL é ignorado; o webhook é o de OA_WEBHOOK_URL.
        await self._session.commit()
        return first

    async def apply_update(self, merchant: Merchant, update: MerchantUpdate) -> bool:
        """menuUpdated. Devolve True quando é preciso reler o cardápio."""
        if update.merchantStatus:
            merchant.status = update.merchantStatus
            await self._session.commit()
        # No MVP a atualização parcial relê o merchant inteiro.
        return bool(update.entityType) or not update.merchantStatus

    async def status(self, merchant_id: str) -> dict[str, Any]:
        read = await self._merchants.latest_read(merchant_id)
        if read is None:
            raise NotFound("O cardápio deste merchant ainda não foi lido")
        result = {"lastRead": read.last_read, "status": read.status}
        if read.more_info:
            result["moreInfo"] = read.more_info
        return result

    async def _all(self) -> list[Merchant]:
        if found := await self._merchants.all():
            return found
        raise NotFound("Nenhuma loja: rode `make merchant` ou faça o merchantOnboarding pelo hub")
