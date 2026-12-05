"""Leitura do cardápio (GET /v1/merchant) e registro de cada tentativa (Q4)."""

from datetime import datetime, timedelta
from typing import Any

from app.clients.http import HttpClient
from app.clients.merchant_client import fetch_menu
from app.core import spec
from app.core.clock import now, timestamp
from app.core.database import Sessions
from app.core.errors import BadRequest
from app.models import Merchant, MerchantRead
from app.repositories.merchants import MerchantRepository

MAX_TTL = 86400


def expired(read: MerchantRead) -> bool:
    return now() >= datetime.fromisoformat(read.last_read) + timedelta(seconds=read.ttl or 0)


class MenuService:
    """Abre as próprias sessões: roda também em tarefa de fundo, depois da resposta."""

    def __init__(self, sessions: Sessions, http: HttpClient, timeout: float) -> None:
        self._sessions = sessions
        self._http = http
        self._timeout = timeout

    async def read(self, merchant_id: str) -> MerchantRead:
        async with self._sessions() as session:
            merchants = MerchantRepository(session)
            merchant = await merchants.get_one(merchant_id)
            if not merchant.get_merchant_url:
                raise BadRequest("Merchant sem URL de GET /v1/merchant")
            read = MerchantRead(merchant_id=merchant_id)
            merchants.add_read(read)
            await session.commit()
            payload, failure = await self._checked(merchant)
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

    async def _checked(self, merchant: Merchant) -> tuple[dict[str, Any] | None, str | None]:
        payload, failure = await fetch_menu(
            self._http, merchant.get_merchant_url or "", merchant.api_key, self._timeout
        )
        if failure:
            return None, failure
        if problems := spec.errors("Merchant", payload):
            return None, f"Cardápio fora da spec: {'; '.join(problems)}"
        if payload["id"] != merchant.id:
            return None, f"O cardápio é de outro merchant (id {payload['id']})"
        return payload, None
