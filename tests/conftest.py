import os
import threading
from collections.abc import Iterator

import numpy as np
import psycopg
import pytest
from gemini_falso import GeminiFalso
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from consulta_legal.banco import Conexao, conectar, criar_tabelas
from consulta_legal.config import settings
from consulta_legal.embeddings import Vetor

BANCO_DE_TESTE = "consulta_legal_teste"


@pytest.fixture(scope="session")
def url_teste() -> str:
    """Cria um banco separado, para os testes nunca tocarem nos dados reais."""
    url = settings.database_url.get_secret_value()
    try:
        with psycopg.connect(url, autocommit=True, connect_timeout=5) as conexao:
            consulta = "SELECT 1 FROM pg_database WHERE datname = %s"
            if not conexao.execute(consulta, (BANCO_DE_TESTE,)).fetchone():
                conexao.execute(f"CREATE DATABASE {BANCO_DE_TESTE}")
    except psycopg.OperationalError:
        if os.getenv("CI"):
            raise  # no CI o banco é obrigatório
        pytest.skip("PostgreSQL fora do ar: rode `docker compose up -d --wait`")
    return make_conninfo(**{**conninfo_to_dict(url), "dbname": BANCO_DE_TESTE})


@pytest.fixture
def conexao(url_teste: str) -> Iterator[Conexao]:
    with conectar(url_teste) as aberta:
        yield aberta


class EmbeddingsFalsos:
    """Vetores previsíveis: cada dimensão conta uma palavra do vocabulário."""

    modelo = "falso"
    vocabulario = ["férias", "desistir", "salário", "produto"]

    def __init__(self) -> None:
        self.textos_calculados = 0

    def documentos(self, textos: list[str]) -> list[Vetor]:
        self.textos_calculados += len(textos)
        return [self.consulta(texto) for texto in textos]

    def consulta(self, texto: str) -> Vetor:
        contagem = [texto.lower().count(palavra) + 0.01 for palavra in self.vocabulario]
        return np.array(contagem, dtype=np.float32)


@pytest.fixture
def banco_vazio(conexao: Conexao) -> Conexao:
    conexao.autocommit = True
    conexao.execute("DROP TABLE IF EXISTS vetores, trechos")
    criar_tabelas(conexao)
    return conexao


@pytest.fixture
def gemini_falso() -> Iterator[GeminiFalso]:
    falso = GeminiFalso()
    threading.Thread(target=falso.servidor.serve_forever, args=(0.01,), daemon=True).start()
    yield falso
    falso.servidor.shutdown()
    falso.servidor.server_close()
