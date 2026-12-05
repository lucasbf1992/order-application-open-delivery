"""Dependências compartilhadas, criadas na subida da aplicação."""

from dataclasses import dataclass

import httpx
from fastapi import Request

from oa.config import Settings
from oa.db import Sessions
from oa.services.webhook import WebhookSender


@dataclass
class Context:
    settings: Settings
    sessions: Sessions
    client: httpx.AsyncClient
    webhooks: WebhookSender
    app_id: str
    token_key: bytes


def get_context(request: Request) -> Context:
    return request.app.state.context
