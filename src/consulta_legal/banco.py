"""Conexão com o PostgreSQL e criação das tabelas."""

from typing import Any

import psycopg
from pgvector.psycopg import register_vector

from consulta_legal.config import settings

Conexao = psycopg.Connection[tuple[Any, ...]]


def conectar(url: str | None = None) -> Conexao:
    """Abre uma conexão que já entende o tipo `vector`."""
    conexao = psycopg.connect(url or settings.database_url.get_secret_value(), connect_timeout=5)
    try:
        conexao.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conexao.commit()
        register_vector(conexao)
    except Exception:
        conexao.close()
        raise
    return conexao
