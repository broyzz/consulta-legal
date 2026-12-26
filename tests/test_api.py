from collections.abc import Iterator, Sequence
from typing import Any

import httpx2
import psycopg
import pytest
from conftest import EmbeddingsFalsos
from fastapi.testclient import TestClient
from google.genai.errors import APIError
from pydantic import SecretStr

from consulta_legal.banco import Conexao
from consulta_legal.busca import TrechoEncontrado
from consulta_legal.config import settings
from consulta_legal.divisao import Trecho
from consulta_legal.gemini import ChaveAusente
from consulta_legal.ingestao import gravar_trechos, gravar_vetores
from consulta_legal.main import AVISO, abrir_conexao, app, obter_embeddings, obter_modelo
from consulta_legal.resposta import Geracao, RespostaDoModelo

TRECHOS = [
    Trecho("cdc-art-49", "CDC", "49", 1, "Contratos", "Art. 49. Pode desistir em 7 dias.", "l1"),
    Trecho("clt-art-129", "CLT", "129", 1, "Férias", "Art. 129. Direito a férias.", "l2"),
]


class ModeloSimulado:
    def __init__(self, *citados: str, erro: Exception | None = None) -> None:
        self.citados = list(citados)
        self.erro = erro

    def gerar(self, pergunta: str, trechos: Sequence[TrechoEncontrado]) -> Geracao:
        if self.erro:
            raise self.erro
        conteudo = RespostaDoModelo(
            encontrou=bool(self.citados), resposta="São 7 dias.", trechos_citados=self.citados
        )
        return Geracao(conteudo, 0, 0)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "reranking", False)  # evita baixar o modelo nos testes
    app.dependency_overrides[obter_embeddings] = EmbeddingsFalsos
    app.dependency_overrides[obter_modelo] = lambda: ModeloSimulado("cdc-art-49")
    app.dependency_overrides[abrir_conexao] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def api_com_leis(api: TestClient, banco_vazio: Conexao) -> TestClient:
    gravar_trechos(banco_vazio, TRECHOS)
    gravar_vetores(banco_vazio, EmbeddingsFalsos())
    app.dependency_overrides[abrir_conexao] = lambda: banco_vazio
    return api


def perguntar(api: TestClient, **corpo: Any) -> httpx2.Response:
    return api.post("/perguntas", json={"pergunta": "Posso desistir?", **corpo})


def test_health(api: TestClient) -> None:
    assert api.get("/health").json() == {"status": "ok"}


def test_resposta_no_formato_da_spec(api_com_leis: TestClient) -> None:
    resposta = perguntar(api_com_leis, lei="CDC")
    assert resposta.status_code == 200
    assert resposta.json() == {
        "encontrou": True,
        "resposta": "São 7 dias.",
        "citacoes": [{"trecho_id": "cdc-art-49", "lei": "CDC", "artigo": "49", "link": "l1"}],
        "trechos": [{"id": "cdc-art-49", "texto": "Art. 49. Pode desistir em 7 dias."}],
        "aviso": AVISO,
    }


@pytest.mark.parametrize("citados", [(), ("cdc-art-999",)], ids=["recusa", "citacao-inventada"])
def test_sem_base_nao_ha_citacoes(api_com_leis: TestClient, citados: tuple[str, ...]) -> None:
    app.dependency_overrides[obter_modelo] = lambda: ModeloSimulado(*citados)
    corpo = perguntar(api_com_leis).json()
    assert corpo["encontrou"] is False
    assert corpo["citacoes"] == []
    assert corpo["resposta"].startswith("Não encontrei")


@pytest.mark.parametrize("pergunta", ["", "   ", "a" * 1001])
def test_pergunta_invalida(api: TestClient, pergunta: str) -> None:
    assert perguntar(api, pergunta=pergunta).status_code == 422


@pytest.mark.parametrize("pergunta", ["", "a" * 1001, "nulo \x00"])
def test_pergunta_invalida_e_422_mesmo_sem_banco_e_sem_chave(
    monkeypatch: pytest.MonkeyPatch, pergunta: str
) -> None:
    """Usa as dependências reais: antes, a falta da chave escondia o erro da pergunta."""
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(""))
    monkeypatch.setattr(settings, "embeddings", "gemini")
    monkeypatch.setattr(settings, "database_url", SecretStr("postgresql://x@127.0.0.1:1/x"))
    resposta = perguntar(TestClient(app), pergunta=pergunta)
    assert resposta.status_code == 422
    assert resposta.json()["aviso"] == AVISO
    assert len(resposta.json()["detail"]) == 1


def test_texto_que_nao_e_unicode_valido_e_422(api: TestClient) -> None:
    corpo = b'{"pergunta": "f\\ud800"}'
    resposta = api.post("/perguntas", content=corpo, headers={"content-type": "application/json"})
    assert resposta.status_code == 422


def test_leis_sem_vetores_do_modelo_configurado(api: TestClient, banco_vazio: Conexao) -> None:
    """A busca por palavra acharia algo e esconderia que falta rodar a ingestão."""
    gravar_trechos(banco_vazio, TRECHOS)
    app.dependency_overrides[abrir_conexao] = lambda: banco_vazio
    resposta = perguntar(api)
    assert resposta.status_code == 503
    assert "ingestao" in resposta.json()["detail"]


def test_lei_desconhecida(api: TestClient) -> None:
    assert perguntar(api, lei="CPC").status_code == 422


def test_banco_sem_leis_carregadas(api: TestClient, banco_vazio: Conexao) -> None:
    app.dependency_overrides[abrir_conexao] = lambda: banco_vazio
    resposta = perguntar(api)
    assert resposta.status_code == 503
    assert "ingestao" in resposta.json()["detail"]


def test_banco_fora_do_ar(api: TestClient) -> None:
    def falhar() -> None:
        raise psycopg.OperationalError("conexão recusada")

    app.dependency_overrides[abrir_conexao] = falhar
    assert perguntar(api).status_code == 503


@pytest.mark.parametrize(
    ("erro", "status"),
    [
        (httpx2.ReadTimeout("60 s"), 504),
        (APIError(504, {"error": {"message": "DEADLINE_EXCEEDED"}}), 504),
        (APIError(429, {"error": {"message": "cota"}}), 502),
        (ChaveAusente("Defina GEMINI_API_KEY"), 503),
    ],
)
def test_falhas_do_modelo(api_com_leis: TestClient, erro: Exception, status: int) -> None:
    app.dependency_overrides[obter_modelo] = lambda: ModeloSimulado(erro=erro)
    assert perguntar(api_com_leis).status_code == status


def test_reranking_pode_ser_ligado_e_desligado(
    api_com_leis: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.dependency_overrides[obter_modelo] = lambda: ModeloSimulado()
    monkeypatch.setattr(
        "consulta_legal.busca.pontuar", lambda _, textos: [float("CLT" in t) for t in textos]
    )
    desligado = perguntar(api_com_leis).json()["trechos"]
    monkeypatch.setattr(settings, "reranking", True)
    ligado = perguntar(api_com_leis).json()["trechos"]
    assert [t["id"] for t in desligado] == ["cdc-art-49", "clt-art-129"]
    assert [t["id"] for t in ligado] == ["clt-art-129", "cdc-art-49"]
