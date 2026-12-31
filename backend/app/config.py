"""Configuração lida de variáveis de ambiente (ou de um arquivo .env)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Valor só para desenvolvimento local; o app avisa no log quando ele está em uso.
_DEV_SECRET = "dev-only-secret-change-me-0000000000000000"  # noqa: S105

# Front-end publicado no GitHub Pages e servidores de desenvolvimento do Vite.
DEFAULT_CORS_ORIGINS = (
    "https://felipebarboza1990.github.io,"
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173,"
    "http://localhost:8080"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./smart_stock.db"
    secret_key: str = _DEV_SECRET
    access_token_minutes: int = Field(default=30, ge=1, le=24 * 60)
    refresh_token_days: int = Field(default=7, ge=1, le=90)

    demo_mode: bool = False
    demo_password: str = "demo1234"  # noqa: S105 - senha pública da demonstração (só vale com DEMO_MODE)

    cors_origins: str = DEFAULT_CORS_ORIGINS

    # Tentativas de login com falha por janela de 5 minutos, por IP e usuário.
    login_max_attempts: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def using_dev_secret(self) -> bool:
        return self.secret_key == _DEV_SECRET


@lru_cache
def get_settings() -> Settings:
    return Settings()
