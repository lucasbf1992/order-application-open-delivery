import hashlib
import secrets
import time

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from oa.errors import Unauthorized
from oa.models import Merchant, Token


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue(
    session: AsyncSession, client_id: str, client_secret: str, grant_type: str, ttl: int
) -> str:
    merchant = await session.scalar(select(Merchant).where(Merchant.client_id == client_id))
    secret_matches = merchant is not None and secrets.compare_digest(
        merchant.client_secret.encode(), client_secret.encode()
    )
    if grant_type != "client_credentials" or not secret_matches:
        # A11: a rota só prevê 401 para credencial ou grant_type inválidos.
        raise Unauthorized("Credenciais inválidas")
    token = secrets.token_urlsafe(32)
    await session.execute(delete(Token).where(Token.expires_at <= time.time()))
    session.add(
        Token(token_hash=_hash(token), merchant_id=merchant.id, expires_at=time.time() + ttl)
    )
    await session.commit()
    return token


async def merchant_for(session: AsyncSession, token: str) -> Merchant:
    row = await session.get(Token, _hash(token))
    if row is None or row.expires_at <= time.time():
        raise Unauthorized("Token inválido ou vencido")
    return await session.get_one(Merchant, row.merchant_id)
