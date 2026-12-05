"""Dados criados na primeira subida: identificador desta aplicação (X-App-Id)."""

import uuid

from app.core.database import Sessions
from app.models import AppConfig
from app.repositories.app_config import AppConfigRepository


async def load_app_id(sessions: Sessions) -> str:
    """Identificador desta Ordering Application (X-App-Id / sourceAppId), gerado uma só vez."""
    async with sessions() as session:
        configs = AppConfigRepository(session)
        row = await configs.get("app_id")
        if row is None:
            row = AppConfig(key="app_id", value=str(uuid.uuid4()))
            configs.add(row)
            await session.commit()
        return row.value
