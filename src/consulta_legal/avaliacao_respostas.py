"""Mede recusas, citações, fidelidade, tempo e custo das respostas. Usa a chave do Gemini.

Uso: python -m consulta_legal.avaliacao_respostas --orquestracao sdk
"""

import argparse
import asyncio
import math
import time
from collections.abc import Callable
from datetime import date
from statistics import mean, median
from typing import TYPE_CHECKING, Any

from consulta_legal.avaliacao_busca import Pergunta, carregar_perguntas, salvar
from consulta_legal.banco import Conexao, conectar
from consulta_legal.com_langchain import criar_cadeia, criar_chat
from consulta_legal.config import settings
from consulta_legal.embeddings import criar_embeddings
from consulta_legal.resposta import Execucao, criar_modelo, responder

if TYPE_CHECKING:
    from ragas.metrics.collections import Faithfulness

# Dólares por milhão de tokens (entrada, saída), conferidos em 2026-12-26 em
# https://ai.google.dev/gemini-api/docs/pricing
PRECOS = {"gemini-3.5-flash-lite": (0.30, 2.50)}

GEMINI_COMPATIVEL_COM_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai/"
TENTATIVAS = 8
AMOSTRA_PARA_REVISAO = 10

Responder = Callable[[str], Execucao]


def criar_responder(orquestracao: str, conexao: Conexao) -> Responder:
    embeddings = criar_embeddings(TENTATIVAS)
    if orquestracao == "langchain":
        cadeia = criar_cadeia(conexao, embeddings, criar_chat(TENTATIVAS))
        return lambda pergunta: cadeia.invoke({"pergunta": pergunta})
    modelo = criar_modelo(TENTATIVAS)
    return lambda pergunta: responder(conexao, embeddings, modelo, pergunta)


def criar_juiz(url: str = GEMINI_COMPATIVEL_COM_OPENAI) -> "Faithfulness":
    # Importados aqui porque levam segundos para carregar e só são usados nesta etapa.
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import Faithfulness

    cliente = AsyncOpenAI(
        api_key=settings.gemini_api_key.get_secret_value(), base_url=url, max_retries=TENTATIVAS
    )
    # O limite padrão do Ragas é curto para respostas com muitas afirmações.
    juiz = llm_factory(settings.modelo_de_resposta, client=cliente, max_tokens=8192)
    return Faithfulness(llm=juiz)


def avaliar(perguntas: list[Pergunta], responder: Responder, intervalo: float) -> list[Any]:
    linhas = []
    for pergunta in perguntas:
        inicio = time.perf_counter()
        execucao = responder(pergunta.pergunta)
        segundos = time.perf_counter() - inicio
        conferida = execucao.conferida
        linhas.append(
            {
                "id": pergunta.id,
                "pergunta": pergunta.pergunta,
                "esperado": pergunta.artigos,
                "encontrou": conferida.encontrou,
                "resposta": conferida.resposta,
                "citados": [t.id for t in conferida.citados],
                "citou_o_artigo_esperado": any(
                    t.lei == pergunta.lei and t.artigo in pergunta.artigos
                    for t in conferida.citados
                ),
                "motivo_da_rejeicao": conferida.motivo_da_rejeicao,
                "segundos": round(segundos, 2),
                "tokens_de_entrada": execucao.geracao.tokens_de_entrada,
                "tokens_de_saida": execucao.geracao.tokens_de_saida,
                "fidelidade": None,
                "contextos": [t.texto for t in execucao.trechos],
            }
        )
        print(f"  {len(linhas)}/{len(perguntas)}", end="\r", flush=True)
        time.sleep(intervalo)
    return linhas


async def medir_fidelidade(linhas: list[Any], juiz: "Faithfulness", intervalo: float) -> None:
    """Fidelidade: parte das afirmações da resposta que os trechos sustentam. Ignora recusas."""
    for linha in linhas:
        if linha["encontrou"]:
            try:
                nota = await juiz.ascore(linha["pergunta"], linha["resposta"], linha["contextos"])
            except Exception as erro:  # uma falha do juiz não pode perder as outras notas
                print(f"Sem nota para a pergunta {linha['id']}: {type(erro).__name__}")
                continue
            linha["fidelidade"] = None if math.isnan(nota.value) else round(nota.value, 3)
            await asyncio.sleep(intervalo)


def resumir(linhas: list[Any], modelo: str) -> dict[str, Any]:
    com_resposta = [x for x in linhas if x["esperado"]]
    sem_resposta = [x for x in linhas if not x["esperado"]]
    notas = [x["fidelidade"] for x in linhas if x["fidelidade"] is not None]
    precos = PRECOS.get(modelo)
    return {
        "recusas_corretas": f"{sum(not x['encontrou'] for x in sem_resposta)}/{len(sem_resposta)}",
        "respondidas": f"{sum(x['encontrou'] for x in com_resposta)}/{len(com_resposta)}",
        "citou_o_artigo_esperado": (
            f"{sum(x['citou_o_artigo_esperado'] for x in com_resposta)}/{len(com_resposta)}"
        ),
        "rejeitadas_na_conferencia": sum(x["motivo_da_rejeicao"] is not None for x in linhas),
        "fidelidade_media": round(mean(notas), 3) if notas else None,
        "respostas_com_fidelidade": len(notas),
        "tempo_mediano_s": median(x["segundos"] for x in linhas),
        "custo_medio_usd": precos
        and round(
            mean(
                (x["tokens_de_entrada"] * precos[0] + x["tokens_de_saida"] * precos[1]) / 1e6
                for x in linhas
            ),
            6,
        ),
    }


def main() -> None:
    leitor = argparse.ArgumentParser(description="Avalia as respostas com o Gemini.")
    leitor.add_argument("--orquestracao", choices=["sdk", "langchain"], default="sdk")
    leitor.add_argument("--sem-fidelidade", action="store_true", help="não chama o Ragas")
    leitor.add_argument("--intervalo", type=float, default=0, help="pausa entre chamadas, em s")
    opcoes = leitor.parse_args()

    with conectar() as conexao:
        responder = criar_responder(opcoes.orquestracao, conexao)
        linhas = avaliar(carregar_perguntas(), responder, opcoes.intervalo)
    respondidas = [x for x in linhas if x["encontrou"]]
    for linha in respondidas[:: max(1, len(respondidas) // AMOSTRA_PARA_REVISAO)]:
        linha["revisao_humana"] = "pendente"

    def salvar_resultado() -> dict[str, Any]:
        resumo = resumir(linhas, settings.modelo_de_resposta)
        conteudo = {
            "data": date.today().isoformat(),
            "modelo": settings.modelo_de_resposta,
            "juiz": None if opcoes.sem_fidelidade else settings.modelo_de_resposta,
            "embeddings": criar_embeddings(TENTATIVAS).modelo,
            "orquestracao": opcoes.orquestracao,
            "resumo": resumo,
            "linhas": linhas,
        }
        salvar(f"respostas-{opcoes.orquestracao}", conteudo)
        return resumo

    resumo = salvar_resultado()  # antes do Ragas, para não perder as respostas se ele falhar
    if not opcoes.sem_fidelidade:
        asyncio.run(medir_fidelidade(linhas, criar_juiz(), opcoes.intervalo))
        resumo = salvar_resultado()
    for nome, valor in resumo.items():
        print(f"{nome}: {valor}")


if __name__ == "__main__":
    main()
