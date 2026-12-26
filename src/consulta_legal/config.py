"""Configurações lidas do ambiente ou do arquivo .env."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"
    database_url: SecretStr = SecretStr(
        "postgresql://consulta:consulta@localhost:5442/consulta_legal"
    )
    gemini_api_key: SecretStr = SecretStr("")


settings = Settings()
