import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from oa.models import AppConfig, Base

Sessions = async_sessionmaker[AsyncSession]


def create_engine(db_path: str) -> AsyncEngine:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def configure(connection: object, _record: object) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def load_app_id(sessions: Sessions) -> str:
    """Identificador desta Ordering Application (X-App-Id / sourceAppId), gerado uma só vez."""
    async with sessions() as session:
        row = await session.get(AppConfig, "app_id")
        if row is None:
            row = AppConfig(key="app_id", value=str(uuid.uuid4()))
            session.add(row)
            await session.commit()
        return row.value


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.context.sessions() as session:
        yield session
