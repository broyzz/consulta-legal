import os
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from consulta_legal.banco import Conexao, conectar
from consulta_legal.config import settings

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
