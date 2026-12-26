"""Exercita o SDK do Gemini e o LangChain de verdade contra um servidor HTTP local."""

import json

import pytest
from conftest import EmbeddingsFalsos
from fastapi.testclient import TestClient
from gemini_falso import GeminiFalso
from google import genai
from google.genai import types
from langchain_google_genai import ChatGoogleGenerativeAI

from consulta_legal.banco import Conexao
from consulta_legal.busca import ModoDeBusca
from consulta_legal.com_langchain import criar_cadeia
from consulta_legal.config import settings
from consulta_legal.divisao import Trecho
from consulta_legal.ingestao import gravar_trechos, gravar_vetores
from consulta_legal.main import abrir_conexao, app, obter_embeddings, obter_modelo
from consulta_legal.resposta import INSTRUCOES, Execucao, ModeloGemini, responder

PERGUNTA = "Posso desistir da compra?"


@pytest.fixture
def leis(banco_vazio: Conexao) -> Conexao:
    texto = "Art. 49. Pode desistir em 7 dias."
    gravar_trechos(banco_vazio, [Trecho("cdc-art-49", "CDC", "49", 1, "", texto, "link")])
    gravar_vetores(banco_vazio, EmbeddingsFalsos())
    return banco_vazio


def modelo_do_sdk(url: str) -> ModeloGemini:
    opcoes = types.HttpOptions(base_url=url, timeout=1000)
    return ModeloGemini(genai.Client(api_key="falsa", http_options=opcoes), "modelo")


def executar(orquestracao: str, conexao: Conexao, url: str) -> Execucao:
    embeddings, modo = EmbeddingsFalsos(), ModoDeBusca.HIBRIDA
    if orquestracao == "sdk":
        return responder(conexao, embeddings, modelo_do_sdk(url), PERGUNTA, "CDC", modo)
    chat = ChatGoogleGenerativeAI(model="modelo", api_key="falsa", base_url=url, max_retries=1)
    cadeia = criar_cadeia(conexao, embeddings, chat, modo)
    return cadeia.invoke({"pergunta": PERGUNTA, "lei": "CDC"})


@pytest.mark.parametrize("orquestracao", ["sdk", "langchain"])
@pytest.mark.parametrize(("citado", "aceita"), [("cdc-art-49", True), ("cdc-art-999", False)])
def test_sdk_e_langchain_se_comportam_igual(
    leis: Conexao, gemini_falso: GeminiFalso, orquestracao: str, citado: str, aceita: bool
) -> None:
    gemini_falso.conteudo = {
        "encontrou": True,
        "resposta": "São 7 dias.",
        "trechos_citados": [citado],
    }
    execucao = executar(orquestracao, leis, gemini_falso.url)
    assert execucao.conferida.encontrou is aceita
    assert [t.id for t in execucao.conferida.citados] == (["cdc-art-49"] if aceita else [])
    assert (execucao.geracao.tokens_de_entrada, execucao.geracao.tokens_de_saida) == (100, 25)

    [pedido] = gemini_falso.pedidos
    assert pedido["systemInstruction"]["parts"][0]["text"] == INSTRUCOES
    mensagem = json.loads(pedido["contents"][0]["parts"][0]["text"])
    assert mensagem["pergunta"] == PERGUNTA
    assert [t["id"] for t in mensagem["trechos"]] == ["cdc-art-49"]


@pytest.mark.parametrize(
    ("status_do_gemini", "espera", "esperado"), [(200, 1.5, 504), (504, 0, 504), (429, 0, 502)]
)
def test_api_traduz_erros_reais_do_sdk(
    leis: Conexao,
    gemini_falso: GeminiFalso,
    monkeypatch: pytest.MonkeyPatch,
    status_do_gemini: int,
    espera: float,
    esperado: int,
) -> None:
    gemini_falso.status, gemini_falso.espera = status_do_gemini, espera
    monkeypatch.setattr(settings, "reranking", False)
    monkeypatch.setitem(app.dependency_overrides, abrir_conexao, lambda: leis)
    monkeypatch.setitem(app.dependency_overrides, obter_embeddings, EmbeddingsFalsos)
    monkeypatch.setitem(
        app.dependency_overrides, obter_modelo, lambda: modelo_do_sdk(gemini_falso.url)
    )
    resposta = TestClient(app).post("/perguntas", json={"pergunta": PERGUNTA})
    assert resposta.status_code == esperado
