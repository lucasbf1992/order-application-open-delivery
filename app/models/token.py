from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Token(Base):
    __tablename__ = "tokens"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    expires_at: Mapped[float]
