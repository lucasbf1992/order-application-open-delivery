"""Token da credencial única do hub. O token não pertence a nenhuma loja (H12)."""

import hashlib
import secrets
import time

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from oa.config import Settings
from oa.errors import Unauthorized
from oa.models import Token


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _same(received: str, expected: str) -> bool:
    return secrets.compare_digest(received.encode(), expected.encode())


async def issue(
    session: AsyncSession, settings: Settings, client_id: str, client_secret: str, grant_type: str
) -> str:
    id_matches = _same(client_id, settings.client_id)
    secret_matches = _same(client_secret, settings.client_secret)
    if grant_type != "client_credentials" or not (id_matches and secret_matches):
        # A11: a rota só prevê 401 para credencial ou grant_type inválidos.
        raise Unauthorized("Credenciais inválidas")
    token = secrets.token_urlsafe(32)
    await session.execute(delete(Token).where(Token.expires_at <= time.time()))
    session.add(Token(token_hash=_hash(token), expires_at=time.time() + settings.token_ttl))
    await session.commit()
    return token


async def verify(session: AsyncSession, token: str) -> None:
    row = await session.get(Token, _hash(token))
    if row is None or row.expires_at <= time.time():
        raise Unauthorized("Token inválido ou vencido")
