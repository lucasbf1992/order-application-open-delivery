"""Envio HTTP do webhook. Assinatura e tentativas ficam no serviço."""

import httpx

from app.clients.http import HttpClient


class WebhookClient:
    def __init__(self, http: HttpClient) -> None:
        self._http = http

    async def post(
        self, url: str, body: bytes, headers: dict[str, str], timeout: float
    ) -> tuple[int | None, str | None]:
        """Devolve (status HTTP, None) ou (None, erro de transporte)."""
        try:
            response = await self._http.post(url, content=body, headers=headers, timeout=timeout)
        except (httpx.HTTPError, httpx.InvalidURL) as failure:
            return None, f"{type(failure).__name__} {failure}"
        return response.status_code, None
