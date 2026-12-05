"""Restrições pela origem da chamada. Cabeçalhos como X-Forwarded-For não são considerados."""

import ipaddress
import logging
import re
from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.core.config import Settings
from app.core.errors import Forbidden, problem

logger = logging.getLogger("oa.network")

LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?", re.IGNORECASE)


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


def guard_default_secret(request: Request, settings: Settings) -> None:
    if settings.local_access_only:
        require_local(
            request,
            "Com a credencial padrão, a API só aceita chamadas desta máquina: "
            "defina OA_CLIENT_SECRET no .env para acessar pela rede",
        )


async def require_local_host(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Contra DNS rebinding: um site que aponta o próprio nome para esta máquina faz o navegador
    chamar a API por conexão local; só o cabeçalho Host revela o nome usado."""
    host = request.headers.get("host", "")
    if LOCAL_HOST.fullmatch(host):
        return await call_next(request)
    logger.warning("Host %r recusado em %s", host[:100], request.scope["path"])
    return problem(
        403,
        "Com a credencial padrão, o cabeçalho Host deve ser localhost, 127.0.0.1 ou [::1]: "
        "defina OA_CLIENT_SECRET no .env para usar outro nome ou endereço",
    )
