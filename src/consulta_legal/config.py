"""Configurações lidas do ambiente ou do arquivo .env."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"
    database_url: SecretStr = SecretStr(
        "postgresql://consulta:consulta@localhost:5442/consulta_legal"
    )
    gemini_api_key: SecretStr = SecretStr("")
    # Só para ensaios com um servidor simulado. Vazio, usa o Gemini real.
    gemini_url: str = ""

    # "local" roda na própria máquina, sem chave e sem custo.
    embeddings: Literal["gemini", "local"] = "gemini"
    modelo_de_embeddings: str = "gemini-embedding-2"
    modelo_de_resposta: str = "gemini-3.5-flash-lite"

    # Desligado, a API usa a busca híbrida sem reordenar os resultados.
    reranking: bool = True


settings = Settings()
