"""Restrições pela origem da conexão. Cabeçalhos como X-Forwarded-For não são considerados."""

import ipaddress
import logging

from fastapi import Request

from oa.context import Context
from oa.errors import Forbidden

logger = logging.getLogger("oa.network")


def is_local(request: Request) -> bool:
    if request.client is None:
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def require_local(request: Request, reason: str) -> None:
    if not is_local(request):
        host = request.client.host if request.client else "desconhecida"
        logger.warning("Chamada de %s recusada em %s", host, request.url.path)
        raise Forbidden(reason)


def guard_default_secret(request: Request, context: Context) -> None:
    if context.settings.local_access_only:
        require_local(
            request,
            "Com a credencial padrão, a API só aceita chamadas desta máquina: "
            "defina OA_CLIENT_SECRET no .env para acessar pela rede",
        )
