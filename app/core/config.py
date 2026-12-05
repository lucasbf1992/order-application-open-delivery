from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Padrões públicos (estão no repositório): servem para uso local.
DEFAULT_CLIENT_ID = "hub-local"
DEFAULT_CLIENT_SECRET = "hub-local-secret"


class Settings(BaseSettings):
    """Lidas do ambiente e do .env; variável ausente ou vazia usa o padrão."""

    model_config = SettingsConfigDict(
        env_prefix="OA_", env_file=".env", env_ignore_empty=True, extra="ignore"
    )

    port: int = 8100
    public_base_url: str = "http://localhost:8100"
    db_path: str = "data/oa.sqlite"
    # Credencial única do hub, válida para todas as lojas (H12, desvio D1).
    client_id: str = DEFAULT_CLIENT_ID
    client_secret: str = DEFAULT_CLIENT_SECRET
    # Webhook único de todas as lojas; sem ele, há só polling.
    webhook_url: str | None = None
    token_ttl: int = 3600
    webhook_enabled: bool = True
    webhook_timeout: float = 5
    webhook_retries: int = 3
    merchant_timeout: float = 10
    taxa_entrega: Decimal = Decimal("5.00")
    auto_avanco: bool = False
    auto_intervalo: float = 10
    sim_enabled: bool = True
    merchant_api_key: str | None = None

    @property
    def local_access_only(self) -> bool:
        """Com o segredo público, a API só atende a própria máquina."""
        return self.client_secret == DEFAULT_CLIENT_SECRET

    def default_credentials(self) -> list[str]:
        """Variáveis da credencial que estão com o padrão público."""
        current = {
            "OA_CLIENT_ID": self.client_id == DEFAULT_CLIENT_ID,
            "OA_CLIENT_SECRET": self.client_secret == DEFAULT_CLIENT_SECRET,
        }
        return [name for name, is_default in current.items() if is_default]


@lru_cache
def get_settings() -> Settings:
    """Configuração da aplicação. Testes trocam por `app.dependency_overrides`."""
    return Settings()
