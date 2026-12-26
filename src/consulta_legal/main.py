"""API de perguntas sobre as leis."""

import logging
from collections.abc import Iterator
from typing import Annotated, Any, Literal

import httpx2
import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from google.genai.errors import APIError
from pydantic import BaseModel, StringConstraints

from consulta_legal.banco import Conexao, LeisNaoCarregadas, conectar
from consulta_legal.busca import ModoDeBusca
from consulta_legal.config import settings
from consulta_legal.embeddings import Embeddings, criar_embeddings
from consulta_legal.gemini import ChaveAusente, RespostaInvalida
from consulta_legal.resposta import Modelo, criar_modelo, responder

logging.basicConfig(level=settings.log_level)
log = logging.getLogger(__name__)

AVISO = "Conteúdo informativo. Não é aconselhamento jurídico."

app = FastAPI(title="consulta-legal")


class Pergunta(BaseModel):
    pergunta: Annotated[
        # O PostgreSQL não aceita o caractere nulo.
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$"
        ),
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


# As dependências recebem a pergunta para só rodarem se ela for válida. Sem isso, uma pergunta
# vazia daria 503 quando faltasse o banco ou a chave.
def abrir_conexao(entrada: Pergunta) -> Iterator[Conexao]:
    with conectar() as conexao:
        yield conexao


# Funções com nome próprio: `Depends` leria `tentativas` como parâmetro da URL.
def obter_embeddings(entrada: Pergunta) -> Embeddings:
    return criar_embeddings()


def obter_modelo(entrada: Pergunta) -> Modelo:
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
    execucao = responder(conexao, embeddings, modelo, entrada.pergunta, entrada.lei, modo)
    conferida = execucao.conferida
    return Resposta(
        encontrou=conferida.encontrou,
        resposta=conferida.resposta,
        citacoes=[
            Citacao(trecho_id=t.id, lei=t.lei, artigo=t.artigo, link=t.link)
            for t in conferida.citados
        ],
        trechos=[TrechoEnviado(id=t.id, texto=t.texto) for t in execucao.trechos],
    )


def _erro(status: int, mensagem: str) -> JSONResponse:
    return JSONResponse({"detail": mensagem, "aviso": AVISO}, status_code=status)


@app.exception_handler(RequestValidationError)
def pergunta_invalida(_: Request, erro: RequestValidationError) -> JSONResponse:
    """Acrescenta o aviso e junta o mesmo erro visto por mais de uma dependência."""
    detalhes: list[dict[str, Any]] = []
    for item in erro.errors():
        # O texto recebido não volta na resposta: pode ter caracteres que o JSON não aceita.
        detalhe = {"type": item["type"], "loc": list(item["loc"]), "msg": item["msg"]}
        if detalhe not in detalhes:
            detalhes.append(detalhe)
    return JSONResponse({"detail": detalhes, "aviso": AVISO}, status_code=422)


@app.exception_handler(psycopg.OperationalError)
def banco_fora_do_ar(_: Request, erro: Exception) -> JSONResponse:
    log.error("Banco fora do ar: %s", erro)
    return _erro(503, "Banco de dados fora do ar.")


@app.exception_handler(psycopg.errors.UndefinedTable)
@app.exception_handler(LeisNaoCarregadas)
def banco_sem_dados(_: Request, erro: Exception) -> JSONResponse:
    return _erro(503, str(LeisNaoCarregadas()))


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
