from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Token


class TokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, token_hash: str) -> Token | None:
        return await self._session.get(Token, token_hash)

    def add(self, token: Token) -> None:
        self._session.add(token)

    async def delete_expired(self, now: float) -> None:
        await self._session.execute(delete(Token).where(Token.expires_at <= now))
