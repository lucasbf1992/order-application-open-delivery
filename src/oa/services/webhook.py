"""Envio do webhook newEvent. O webhook só avisa: o evento sai do polling apenas com ack."""

import asyncio
import hashlib
import hmac
import json
import logging
import time

import httpx

from oa.config import Settings
from oa.db import Sessions
from oa.models import Event, Merchant, WebhookDelivery

RETRY_DELAYS = (1, 5, 30)
logger = logging.getLogger("oa.webhook")


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class WebhookSender:
    """Envia em segundo plano, mantendo a ordem dos eventos de cada pedido."""

    def __init__(
        self, sessions: Sessions, client: httpx.AsyncClient, settings: Settings, app_id: str
    ) -> None:
        self._sessions = sessions
        self._client = client
        self._settings = settings
        self._app_id = app_id
        self._last_by_order: dict[str, asyncio.Task[None]] = {}

    def enqueue(self, event: Event) -> None:
        if not self._settings.webhook_enabled:
            return
        previous = self._last_by_order.get(event.order_id)
        task = asyncio.create_task(self._send_after(previous, event))
        self._last_by_order[event.order_id] = task
        task.add_done_callback(lambda done: self._forget(event.order_id, done))

    async def drain(self) -> None:
        """Espera os envios em andamento."""
        while self._last_by_order:
            await asyncio.wait(list(self._last_by_order.values()))
            await asyncio.sleep(0)

    async def close(self, grace: float = 2) -> None:
        """Encerra: dá um prazo aos envios e cancela os que estiverem esperando nova tentativa."""
        # Cancelar no meio de uma operação do SQLite trava o encerramento, daí o prazo.
        try:
            await asyncio.wait_for(self.drain(), grace)
        except TimeoutError:
            logger.warning("Encerrando com webhooks pendentes; os eventos seguem no polling")
        pending = list(self._last_by_order.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    def _forget(self, order_id: str, task: asyncio.Task[None]) -> None:
        if self._last_by_order.get(order_id) is task:
            del self._last_by_order[order_id]
        if not task.cancelled() and task.exception():
            logger.error("Erro no envio do webhook", exc_info=task.exception())

    async def _send_after(self, previous: asyncio.Task[None] | None, event: Event) -> None:
        if previous:
            await asyncio.wait([previous])
        async with self._sessions() as session:
            merchant = await session.get_one(Merchant, event.merchant_id)
        if not merchant.orders_webhook_url:
            return
        body = json.dumps(event.payload, separators=(",", ":"), ensure_ascii=False).encode()
        headers = {
            "Content-Type": "application/json",
            "X-App-Id": self._app_id,
            "X-App-MerchantId": merchant.id,
            "X-App-Signature": sign(merchant.client_secret, body),
        }
        attempts = self._settings.webhook_retries
        for attempt in range(1, attempts + 1):
            if await self._attempt(event, merchant.orders_webhook_url, body, headers, attempt):
                return
            if attempt < attempts:
                await asyncio.sleep(RETRY_DELAYS[min(attempt, len(RETRY_DELAYS)) - 1])

    async def _attempt(
        self, event: Event, url: str, body: bytes, headers: dict[str, str], attempt: int
    ) -> bool:
        started = time.monotonic()
        status_code, error = None, None
        try:
            response = await self._client.post(
                url, content=body, headers=headers, timeout=self._settings.webhook_timeout
            )
            status_code = response.status_code
        except (httpx.HTTPError, httpx.InvalidURL) as failure:
            error = f"{type(failure).__name__} {failure}"
        async with self._sessions() as session:
            session.add(
                WebhookDelivery(
                    event_id=event.event_id,
                    url=url,
                    attempt=attempt,
                    status_code=status_code,
                    error=error,
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            )
            await session.commit()
        logger.info("webhook %s tentativa %s: %s", event.event_type, attempt, status_code or error)
        return status_code in (200, 204)
