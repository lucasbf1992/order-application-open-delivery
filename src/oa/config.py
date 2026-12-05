from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OA_", env_file=".env", extra="ignore")

    port: int = 8100
    public_base_url: str = "http://localhost:8100"
    db_path: str = "data/oa.sqlite"
    # Credencial única do hub, válida para todas as lojas (H12, desvio D1).
    client_id: str | None = None
    client_secret: str | None = None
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

    def missing_credentials(self) -> str | None:
        """Mensagem de erro quando falta a credencial obrigatória."""
        required = {"OA_CLIENT_ID": self.client_id, "OA_CLIENT_SECRET": self.client_secret}
        if missing := [name for name, value in required.items() if not value]:
            return f"Defina {' e '.join(missing)} no .env (veja .env.example)"
        return None
