"""Conexão com o PostgreSQL e criação das tabelas."""

from typing import Any

import psycopg
from pgvector.psycopg import register_vector

from consulta_legal.config import settings

# Os vetores ficam separados dos trechos para que dois modelos possam ser comparados.
# Sem índice aproximado: com 1.284 trechos, a busca exata já é rápida.
TABELAS = """
CREATE TABLE IF NOT EXISTS trechos (
    id text PRIMARY KEY,
    lei text NOT NULL,
    artigo text NOT NULL,
    parte integer NOT NULL,
    texto text NOT NULL,
    texto_para_busca text NOT NULL,
    link text NOT NULL,
    palavras tsvector GENERATED ALWAYS AS (to_tsvector('portuguese', texto_para_busca)) STORED
);
CREATE INDEX IF NOT EXISTS trechos_palavras ON trechos USING gin (palavras);
CREATE TABLE IF NOT EXISTS vetores (
    trecho_id text REFERENCES trechos ON DELETE CASCADE,
    modelo text,
    vetor vector NOT NULL,
    PRIMARY KEY (trecho_id, modelo)
);
"""

Conexao = psycopg.Connection[tuple[Any, ...]]


class LeisNaoCarregadas(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Leis não carregadas. Rode: uv run python -m consulta_legal.ingestao")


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


def criar_tabelas(conexao: Conexao) -> None:
    with conexao.transaction():
        conexao.execute(TABELAS)
