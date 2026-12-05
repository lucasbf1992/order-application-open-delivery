"""Credencial única do hub e tokens (H12). O token não pertence a nenhuma loja."""

import hmac
import logging
import secrets
import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import Sessions
from app.core.errors import Unauthorized
from app.core.security import derive_key, hash_token, new_salt, same
from app.models import AppConfig, Token
from app.repositories.app_config import AppConfigRepository
from app.repositories.tokens import TokenRepository

logger = logging.getLogger("oa.tokens")
_KEY_ROW = "token_key"


async def load_token_key(sessions: Sessions, settings: Settings) -> bytes:
    """Chave dos tokens. Fica a mesma entre reinícios enquanto a credencial não mudar.

    Ao mudar a credencial, sal e chave novos: os tokens anteriores deixam de valer, e voltar
    à credencial antiga não os reativa.
    """
    async with sessions() as session:
        configs = AppConfigRepository(session)
        row = await configs.get(_KEY_ROW)
        if row:
            salt, key = (bytes.fromhex(part) for part in row.value.split(":"))
            if hmac.compare_digest(
                derive_key(settings.client_id, settings.client_secret, salt), key
            ):
                return key
            logger.warning("A credencial mudou: os tokens emitidos antes deixam de valer")
        else:
            row = AppConfig(key=_KEY_ROW)
            configs.add(row)
        salt = new_salt()
        key = derive_key(settings.client_id, settings.client_secret, salt)
        row.value = f"{salt.hex()}:{key.hex()}"
        await session.commit()
        return key


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings, key: bytes) -> None:
        self._session = session
        self._settings = settings
        self._key = key
        self._tokens = TokenRepository(session)

    async def issue(self, client_id: str, client_secret: str, grant_type: str) -> str:
        id_matches = same(client_id, self._settings.client_id)
        secret_matches = same(client_secret, self._settings.client_secret)
        if grant_type != "client_credentials" or not (id_matches and secret_matches):
            # A11: a rota só prevê 401 para credencial ou grant_type inválidos.
            raise Unauthorized("Credenciais inválidas")
        token = secrets.token_urlsafe(32)
        await self._tokens.delete_expired(time.time())
        expires_at = time.time() + self._settings.token_ttl
        self._tokens.add(Token(token_hash=hash_token(token, self._key), expires_at=expires_at))
        await self._session.commit()
        return token

    async def verify(self, token: str) -> None:
        row = await self._tokens.get(hash_token(token, self._key))
        if row is None or row.expires_at <= time.time():
            raise Unauthorized("Token inválido ou vencido")
