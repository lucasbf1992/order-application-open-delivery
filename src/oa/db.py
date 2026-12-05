import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import event, inspect
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from oa.models import AppConfig, Base

Sessions = async_sessionmaker[AsyncSession]


class OutdatedDatabase(RuntimeError):
    """Banco criado por uma versão com tabelas diferentes. Não há migração."""


def check_schema(db_path: str) -> None:
    """Falha se alguma tabela existente difere do modelo atual. Só lê o banco."""
    if not Path(db_path).exists():
        return
    engine = create_sync_engine(f"sqlite:///{db_path}")
    try:
        found = inspect(engine)
        for name in set(found.get_table_names()) & set(Base.metadata.tables):
            columns = {column["name"] for column in found.get_columns(name)}
            if columns != set(Base.metadata.tables[name].columns.keys()):
                raise OutdatedDatabase(
                    f"O banco {db_path} é de uma versão anterior. Rode `make reset` "
                    "(apaga os dados de teste; com OA_DB_PATH próprio, apague o arquivo) "
                    "e suba a API de novo"
                )
    finally:
        engine.dispose()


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
