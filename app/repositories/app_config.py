from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppConfig


class AppConfigRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, key: str) -> AppConfig | None:
        return await self._session.get(AppConfig, key)

    def add(self, row: AppConfig) -> None:
        self._session.add(row)
