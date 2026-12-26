"""API de perguntas sobre as leis."""

import logging
from collections.abc import Iterator
from typing import Annotated, Literal

import httpx2
import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from google.genai.errors import APIError
from pydantic import BaseModel, StringConstraints

from consulta_legal.banco import Conexao, conectar
from consulta_legal.busca import ModoDeBusca, buscar
from consulta_legal.config import settings
from consulta_legal.embeddings import Embeddings, criar_embeddings
from consulta_legal.gemini import ChaveAusente
from consulta_legal.resposta import Modelo, RespostaInvalida, conferir, criar_modelo

logging.basicConfig(level=settings.log_level)
log = logging.getLogger(__name__)

AVISO = "Conteúdo informativo. Não é aconselhamento jurídico."

app = FastAPI(title="consulta-legal")


class Pergunta(BaseModel):
    pergunta: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    lei: Literal["CDC", "CLT"] | None = None


class Citacao(BaseModel):
    trecho_id: str
    lei: str
    artigo: str
    link: str


class TrechoEnviado(BaseModel):
    id: str
    texto: str


class Resposta(BaseModel):
    encontrou: bool
    resposta: str
    citacoes: list[Citacao]
    trechos: list[TrechoEnviado]
    aviso: str = AVISO


class BancoSemDados(RuntimeError):
    pass


def abrir_conexao() -> Iterator[Conexao]:
    with conectar() as conexao:
        yield conexao


# Funções com nome próprio: `Depends` leria `tentativas` como parâmetro da URL.
def obter_embeddings() -> Embeddings:
    return criar_embeddings()


def obter_modelo() -> Modelo:
    return criar_modelo()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/perguntas")
def perguntar(
    entrada: Pergunta,
    conexao: Annotated[Conexao, Depends(abrir_conexao)],
    embeddings: Annotated[Embeddings, Depends(obter_embeddings)],
    modelo: Annotated[Modelo, Depends(obter_modelo)],
) -> Resposta:
    modo = ModoDeBusca.RERANKING if settings.reranking else ModoDeBusca.HIBRIDA
    trechos = buscar(conexao, embeddings, entrada.pergunta, entrada.lei, modo)
    if not trechos:
        raise BancoSemDados
    conferida = conferir(modelo.gerar(entrada.pergunta, trechos).conteudo, trechos)
    return Resposta(
        encontrou=conferida.encontrou,
        resposta=conferida.resposta,
        citacoes=[
            Citacao(trecho_id=t.id, lei=t.lei, artigo=t.artigo, link=t.link)
            for t in conferida.citados
        ],
        trechos=[TrechoEnviado(id=t.id, texto=t.texto) for t in trechos],
    )


def _erro(status: int, mensagem: str) -> JSONResponse:
    return JSONResponse({"detail": mensagem, "aviso": AVISO}, status_code=status)


@app.exception_handler(psycopg.OperationalError)
def banco_fora_do_ar(_: Request, erro: Exception) -> JSONResponse:
    log.error("Banco fora do ar: %s", erro)
    return _erro(503, "Banco de dados fora do ar.")


@app.exception_handler(psycopg.errors.UndefinedTable)
@app.exception_handler(BancoSemDados)
def banco_sem_dados(_: Request, erro: Exception) -> JSONResponse:
    return _erro(503, "Leis não carregadas. Rode: uv run python -m consulta_legal.ingestao")


@app.exception_handler(ChaveAusente)
def chave_ausente(_: Request, erro: Exception) -> JSONResponse:
    return _erro(503, str(erro))


@app.exception_handler(httpx2.TimeoutException)
def modelo_demorou(_: Request, erro: Exception) -> JSONResponse:
    return _erro(504, "O modelo não respondeu a tempo.")


@app.exception_handler(httpx2.TransportError)
@app.exception_handler(APIError)
@app.exception_handler(RespostaInvalida)
def modelo_falhou(_: Request, erro: Exception) -> JSONResponse:
    if isinstance(erro, APIError) and erro.code in (408, 504):
        return _erro(504, "O modelo não respondeu a tempo.")
    log.error("Falha no modelo: %s", erro)
    return _erro(502, "O modelo não conseguiu responder. Tente de novo.")
