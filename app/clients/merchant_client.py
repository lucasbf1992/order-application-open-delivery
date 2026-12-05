"""Leitura do cardápio no Software Service (GET /v1/merchant). Só HTTP; valida o serviço."""

import json
from typing import Any

import httpx

from app.clients.http import HttpClient


async def fetch_menu(
    http: HttpClient, url: str, api_key: str | None, timeout: float
) -> tuple[Any | None, str | None]:
    """Devolve (JSON, None) ou (None, motivo da falha)."""
    headers = {"X-API-KEY": api_key} if api_key else {}
    try:
        response = await http.get(url, headers=headers, timeout=timeout)
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
        return None, f"Falha ao chamar o Software Service: {type(error).__name__} {error}"
    if response.status_code != 200:
        return None, f"Software Service respondeu HTTP {response.status_code}"
    try:
        return response.json(), None
    except json.JSONDecodeError:
        return None, "A resposta não é um JSON"
