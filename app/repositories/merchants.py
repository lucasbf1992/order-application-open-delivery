from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Merchant, MerchantRead


class MerchantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, merchant_id: str) -> Merchant | None:
        return await self._session.get(Merchant, merchant_id)

    async def get_one(self, merchant_id: str) -> Merchant:
        return await self._session.get_one(Merchant, merchant_id)

    async def all(self) -> list[Merchant]:
        return list(await self._session.scalars(select(Merchant)))

    def add(self, merchant: Merchant) -> None:
        self._session.add(merchant)

    async def add_if_absent(self, merchant: Merchant) -> bool:
        """Grava a loja. Se outro pedido gravou a mesma antes, desfaz e devolve False."""
        self._session.add(merchant)
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            return False
        return True

    async def claim_onboarding(self, merchant_id: str) -> bool:
        # UPDATE condicional: entre onboardings simultâneos, só um é o primeiro.
        claimed = await self._session.execute(
            update(Merchant)
            .where(Merchant.id == merchant_id, Merchant.onboarded.is_(False))
            .values(onboarded=True)
        )
        return claimed.rowcount == 1

    async def next_display_id(self, merchant_id: str) -> str:
        # Incremento no próprio banco: pedidos simultâneos não repetem o número.
        query = (
            update(Merchant)
            .where(Merchant.id == merchant_id)
            .values(order_count=Merchant.order_count + 1)
            .returning(Merchant.order_count)
        )
        return f"{await self._session.scalar(query):04d}"

    def add_read(self, read: MerchantRead) -> None:
        self._session.add(read)

    async def latest_read(self, merchant_id: str) -> MerchantRead | None:
        return await self._latest(MerchantRead.merchant_id == merchant_id)

    async def current_menu(self, merchant_id: str) -> MerchantRead | None:
        """Última leitura bem-sucedida: é o cardápio em uso (Q4)."""
        return await self._latest(
            MerchantRead.merchant_id == merchant_id, MerchantRead.status == "SUCCESS"
        )

    async def _latest(self, *conditions: object) -> MerchantRead | None:
        query = select(MerchantRead).where(*conditions).order_by(MerchantRead.id.desc()).limit(1)
        return await self._session.scalar(query)
