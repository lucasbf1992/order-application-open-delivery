"""Token da credencial única do hub. O token não pertence a nenhuma loja (H12).

O banco guarda só o HMAC de cada token, com uma chave refeita sempre que a credencial muda:
assim os tokens emitidos antes da troca deixam de valer.
"""

import hashlib
import hmac
import json
import logging
import secrets
import time

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from oa.config import Settings
from oa.db import Sessions
from oa.errors import Unauthorized
from oa.models import AppConfig, Token

logger = logging.getLogger("oa.tokens")

_KEY_ROW = "token_key"


def _derive(settings: Settings, salt: bytes) -> bytes:
    # scrypt com sal: do que fica no banco não se lê a credencial.
    credential = json.dumps([settings.client_id, settings.client_secret]).encode()
    return hashlib.scrypt(credential, salt=salt, n=2**14, r=8, p=1)


async def load_key(sessions: Sessions, settings: Settings) -> bytes:
    """Chave dos tokens. É a mesma entre reinícios enquanto a credencial não mudar."""
    async with sessions() as session:
        row = await session.get(AppConfig, _KEY_ROW)
        if row:
            salt, key = (bytes.fromhex(part) for part in row.value.split(":"))
            if hmac.compare_digest(_derive(settings, salt), key):
                return key
            logger.warning("A credencial mudou: os tokens emitidos antes deixam de valer")
        else:
            row = AppConfig(key=_KEY_ROW)
            session.add(row)
        # Sal novo a cada troca: voltar à credencial antiga não revive os tokens dela.
        salt = secrets.token_bytes(16)
        key = _derive(settings, salt)
        row.value = f"{salt.hex()}:{key.hex()}"
        await session.commit()
        return key


def _hash(token: str, key: bytes) -> str:
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def _same(received: str, expected: str) -> bool:
    return secrets.compare_digest(received.encode(), expected.encode())


async def issue(
    session: AsyncSession,
    settings: Settings,
    key: bytes,
    client_id: str,
    client_secret: str,
    grant_type: str,
) -> str:
    id_matches = _same(client_id, settings.client_id)
    secret_matches = _same(client_secret, settings.client_secret)
    if grant_type != "client_credentials" or not (id_matches and secret_matches):
        # A11: a rota só prevê 401 para credencial ou grant_type inválidos.
        raise Unauthorized("Credenciais inválidas")
    token = secrets.token_urlsafe(32)
    await session.execute(delete(Token).where(Token.expires_at <= time.time()))
    expires_at = time.time() + settings.token_ttl
    session.add(Token(token_hash=_hash(token, key), expires_at=expires_at))
    await session.commit()
    return token


async def verify(session: AsyncSession, key: bytes, token: str) -> None:
    row = await session.get(Token, _hash(token, key))
    if row is None or row.expires_at <= time.time():
        raise Unauthorized("Token inválido ou vencido")
