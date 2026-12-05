"""Cadastro do merchant e leitura do cardápio no Software Service (GET /v1/merchant)."""

import json
import random
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from oa import spec
from oa.clock import now, timestamp
from oa.db import Sessions
from oa.errors import BadRequest, NotFound
from oa.models import Merchant, MerchantRead
from oa.schemas import MerchantAPIInfo, MerchantUpdate

MAX_TTL = 86400


def _new(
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


async def create(
    session: AsyncSession,
    *,
    merchant_id: str | None,
    name: str | None,
    get_merchant_url: str | None,
    api_key: str | None,
) -> Merchant:
    merchant = _new(merchant_id or str(uuid.uuid4()), name, get_merchant_url, api_key)
    if await session.get(Merchant, merchant.id):
        raise BadRequest(f"Merchant {merchant.id} já existe")
    session.add(merchant)
    await session.commit()
    return merchant


async def get(session: AsyncSession, merchant_id: str) -> Merchant:
    if merchant := await session.get(Merchant, merchant_id):
        return merchant
    raise NotFound(f"Merchant {merchant_id} não encontrado")


async def get_or_create(session: AsyncSession, merchant_id: str) -> Merchant:
    if merchant := await session.get(Merchant, merchant_id):
        return merchant
    merchant = _new(merchant_id, None, None, None)
    session.add(merchant)
    try:
        await session.commit()
    except IntegrityError:
        # Outro onboarding da mesma loja chegou primeiro.
        await session.rollback()
        return await get(session, merchant_id)
    return merchant


async def find(session: AsyncSession, merchant_id: str | None, hint: str = "MERCHANT=") -> Merchant:
    """Loja indicada; o id é opcional quando só existe uma."""
    if merchant_id:
        return await get(session, merchant_id)
    found = await _all(session)
    if len(found) > 1:
        raise BadRequest(f"Há mais de uma loja: informe {hint}<id>")
    return found[0]


async def candidates(session: AsyncSession, merchant_id: str | None) -> list[Merchant]:
    """Lojas que podem receber pedidos: a indicada, ou as abertas em ordem sorteada."""
    if merchant_id:
        return [await get(session, merchant_id)]
    found = [item for item in await _all(session) if item.status == "AVAILABLE"]
    return random.sample(found, len(found))


async def _all(session: AsyncSession) -> list[Merchant]:
    if found := list(await session.scalars(select(Merchant))):
        return found
    raise NotFound("Nenhuma loja: rode `make merchant` ou faça o merchantOnboarding pelo hub")


async def onboard(session: AsyncSession, merchant: Merchant, info: MerchantAPIInfo) -> bool:
    """Grava os dados enviados pelo SS. Devolve True no primeiro cadastro."""
    # UPDATE condicional: entre onboardings simultâneos, só um é o primeiro.
    claimed = await session.execute(
        update(Merchant)
        .where(Merchant.id == merchant.id, Merchant.onboarded.is_(False))
        .values(onboarded=True)
    )
    if info.getMerchantURL:
        # A7: baseURL é a URL completa do endpoint.
        merchant.get_merchant_url = str(info.getMerchantURL.baseURL)
        merchant.api_key = info.getMerchantURL.apiKey
    # D3: ordersWebhookURL é ignorado; o webhook é o de OA_WEBHOOK_URL.
    await session.commit()
    return claimed.rowcount == 1


def api_info(merchant: Merchant) -> dict[str, Any]:
    info: dict[str, Any] = {"orderingAppMerchantId": merchant.ordering_app_merchant_id}
    if merchant.get_merchant_url:
        info["getMerchantURL"] = {"baseURL": merchant.get_merchant_url}
        if merchant.api_key:
            info["getMerchantURL"]["apiKey"] = merchant.api_key
    return info


async def apply_update(session: AsyncSession, merchant: Merchant, update: MerchantUpdate) -> bool:
    """menuUpdated. Devolve True quando é preciso reler o cardápio."""
    if update.merchantStatus:
        merchant.status = update.merchantStatus
        await session.commit()
    # No MVP a atualização parcial relê o merchant inteiro.
    return bool(update.entityType) or not update.merchantStatus


async def read_menu(
    sessions: Sessions, client: httpx.AsyncClient, merchant_id: str, timeout: float
) -> MerchantRead:
    """Lê GET /v1/merchant, valida contra a spec e registra o resultado."""
    async with sessions() as session:
        merchant = await session.get_one(Merchant, merchant_id)
        if not merchant.get_merchant_url:
            raise BadRequest("Merchant sem URL de GET /v1/merchant")
        read = MerchantRead(merchant_id=merchant_id)
        session.add(read)
        await session.commit()
        payload, failure = await _fetch(client, merchant, timeout)
        read.last_read = timestamp()
        read.status = "FAIL" if failure else "SUCCESS"
        read.more_info = failure
        if payload:
            read.payload = payload
            # A spec limita o TTL a 86400 s; valores maiores quebrariam o cálculo da validade.
            read.ttl = min(max(payload["TTL"], 0), MAX_TTL)
            merchant.status = payload["status"]
        await session.commit()
        return read


async def _fetch(
    client: httpx.AsyncClient, merchant: Merchant, timeout: float
) -> tuple[dict[str, Any] | None, str | None]:
    headers = {"X-API-KEY": merchant.api_key} if merchant.api_key else {}
    try:
        response = await client.get(merchant.get_merchant_url, headers=headers, timeout=timeout)
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
        return None, f"Falha ao chamar o Software Service: {type(error).__name__} {error}"
    if response.status_code != 200:
        return None, f"Software Service respondeu HTTP {response.status_code}"
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return None, "A resposta não é um JSON"
    if problems := spec.errors("Merchant", payload):
        return None, f"Cardápio fora da spec: {'; '.join(problems)}"
    if payload["id"] != merchant.id:
        return None, f"O cardápio é de outro merchant (id {payload['id']})"
    return payload, None


async def latest_read(session: AsyncSession, merchant_id: str) -> MerchantRead | None:
    return await _latest(session, MerchantRead.merchant_id == merchant_id)


async def current_menu(session: AsyncSession, merchant_id: str) -> MerchantRead | None:
    """Última leitura bem-sucedida: é o cardápio em uso (Q4)."""
    return await _latest(
        session, MerchantRead.merchant_id == merchant_id, MerchantRead.status == "SUCCESS"
    )


async def _latest(session: AsyncSession, *conditions: Any) -> MerchantRead | None:
    query = select(MerchantRead).where(*conditions).order_by(MerchantRead.id.desc()).limit(1)
    return await session.scalar(query)


def expired(read: MerchantRead) -> bool:
    return now() >= datetime.fromisoformat(read.last_read) + timedelta(seconds=read.ttl or 0)


async def status(session: AsyncSession, merchant_id: str) -> dict[str, Any]:
    read = await latest_read(session, merchant_id)
    if read is None:
        raise NotFound("O cardápio deste merchant ainda não foi lido")
    result = {"lastRead": read.last_read, "status": read.status}
    if read.more_info:
        result["moreInfo"] = read.more_info
    return result
