import contextlib
import json
import os
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import numpy as np
import psycopg
import pytest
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


class GeminiFalso:
    """Servidor HTTP local no formato do Gemini, para exercitar o SDK de verdade."""

    def __init__(self) -> None:
        self.pedidos: list[dict[str, Any]] = []
        self.conteudo: dict[str, Any] = {}
        self.status = 200
        self.espera = 0.0
        falso = self

        class Tratador(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def do_POST(self) -> None:
                tamanho = int(self.headers["content-length"])
                falso.pedidos.append(json.loads(self.rfile.read(tamanho)))
                time.sleep(falso.espera)
                corpo = json.dumps(falso.resposta()).encode()
                with contextlib.suppress(OSError):  # o cliente pode ter desistido
                    self.send_response(falso.status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(corpo)))
                    self.end_headers()
                    self.wfile.write(corpo)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"

    def resposta(self) -> dict[str, Any]:
        if self.status != 200:
            return {"error": {"code": self.status, "message": "erro", "status": "ERRO"}}
        partes = [{"text": json.dumps(self.conteudo)}]
        return {
            "candidates": [{"content": {"role": "model", "parts": partes}, "finishReason": "STOP"}],
            "usageMetadata": {
                "promptTokenCount": 100,
                "candidatesTokenCount": 20,
                "thoughtsTokenCount": 5,
                "totalTokenCount": 125,
            },
        }


@pytest.fixture
def gemini_falso() -> Iterator[GeminiFalso]:
    falso = GeminiFalso()
    threading.Thread(target=falso.servidor.serve_forever, args=(0.01,), daemon=True).start()
    yield falso
    falso.servidor.shutdown()
    falso.servidor.server_close()
