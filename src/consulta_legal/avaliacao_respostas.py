"""Mede recusas, citações, fidelidade, tempo e custo das respostas. Usa a chave do Gemini.

Uso: python -m consulta_legal.avaliacao_respostas
Se parar no meio, o mesmo comando continua de onde parou.
"""

import argparse
import asyncio
import hashlib
import json
import math
import time
from collections.abc import Callable
from datetime import date
from statistics import mean, median
from typing import TYPE_CHECKING, Any

import psycopg

from consulta_legal.avaliacao_busca import PASTA, Pergunta, carregar_perguntas, salvar
from consulta_legal.banco import Conexao, LeisNaoCarregadas, conectar
from consulta_legal.busca import buscar
from consulta_legal.com_langchain import criar_cadeia, criar_chat
from consulta_legal.config import settings
from consulta_legal.embeddings import criar_embeddings
from consulta_legal.gemini import RespostaInvalida, ler_chave
from consulta_legal.linha_de_comando import erros_claros
from consulta_legal.resposta import INSTRUCOES, Execucao, criar_modelo, responder

if TYPE_CHECKING:
    from ragas.metrics.collections import Faithfulness

# Dólares por milhão de tokens (entrada, saída), conferidos em 2026-12-26 em
# https://ai.google.dev/gemini-api/docs/pricing
PRECOS = {"gemini-3.5-flash-lite": (0.30, 2.50)}

GEMINI_COMPATIVEL_COM_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai/"
TENTATIVAS = 8
# A cota gratuita por minuto varia por conta. Cinco segundos dão no máximo 12 chamadas por minuto.
INTERVALO = 5.0
FALHAS_SEGUIDAS_DO_JUIZ = 3
AMOSTRA_PARA_REVISAO = 10

Responder = Callable[[str], Execucao]


class AvaliacaoInterrompida(RuntimeError):
    pass


def criar_responder(orquestracao: str, conexao: Conexao) -> Responder:
    embeddings = criar_embeddings(TENTATIVAS)
    if orquestracao == "langchain":
        cadeia = criar_cadeia(conexao, embeddings, criar_chat(TENTATIVAS))
        return lambda pergunta: cadeia.invoke({"pergunta": pergunta})
    modelo = criar_modelo(TENTATIVAS)
    return lambda pergunta: responder(conexao, embeddings, modelo, pergunta)


def criar_juiz() -> "Faithfulness":
    # Importados aqui porque levam segundos para carregar e só são usados nesta etapa.
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import Faithfulness

    url = f"{settings.gemini_url}/v1beta/openai/" if settings.gemini_url else None
    cliente = AsyncOpenAI(
        api_key=ler_chave(),
        base_url=url or GEMINI_COMPATIVEL_COM_OPENAI,
        max_retries=TENTATIVAS,
    )
    # O limite padrão do Ragas é curto para respostas com muitas afirmações.
    juiz = llm_factory(settings.modelo_de_resposta, client=cliente, max_tokens=8192)
    return Faithfulness(llm=juiz)


def identificar(orquestracao: str) -> dict[str, Any]:
    """O que precisa ser igual para continuar uma avaliação interrompida."""
    return {
        "modelo": settings.modelo_de_resposta,
        "embeddings": criar_embeddings(TENTATIVAS).modelo,
        "orquestracao": orquestracao,
        "instrucoes": hashlib.sha256(INSTRUCOES.encode()).hexdigest()[:12],
        "servidor": "simulado" if settings.gemini_url else "gemini",
    }


def nome_do_arquivo(orquestracao: str) -> str:
    """Um ensaio nunca grava por cima do resultado real."""
    return f"{'simulado-' if settings.gemini_url else ''}respostas-{orquestracao}"


def carregar_linhas(identidade: dict[str, Any], perguntas: list[Pergunta]) -> list[Any]:
    """Linhas aproveitáveis da execução anterior. As que falharam são refeitas."""
    arquivo = PASTA / "resultados" / f"{nome_do_arquivo(identidade['orquestracao'])}.json"
    if not arquivo.exists():
        return []
    anterior = json.loads(arquivo.read_text(encoding="utf-8"))
    if any(anterior.get(campo) != valor for campo, valor in identidade.items()):
        return []
    atuais = {(p.id, p.pergunta, tuple(p.artigos)) for p in perguntas}
    return [
        linha
        for linha in anterior["linhas"]
        if not linha.get("erro")
        and (linha["id"], linha["pergunta"], tuple(linha["esperado"])) in atuais
    ]


def perguntar(pergunta: Pergunta, responder: Responder) -> dict[str, Any]:
    linha: dict[str, Any] = {
        "id": pergunta.id,
        "pergunta": pergunta.pergunta,
        "esperado": pergunta.artigos,
    }
    inicio = time.perf_counter()
    try:
        execucao = responder(pergunta.pergunta)
    except RespostaInvalida as erro:  # não é recusa nem acerto; a próxima execução tenta de novo
        return linha | {"erro": str(erro)}
    segundos = time.perf_counter() - inicio
    conferida = execucao.conferida
    return linha | {
        "encontrou": conferida.encontrou,
        "resposta": conferida.resposta,
        "citados": [t.id for t in conferida.citados],
        "citou_o_artigo_esperado": any(
            t.lei == pergunta.lei and t.artigo in pergunta.artigos for t in conferida.citados
        ),
        "motivo_da_rejeicao": conferida.motivo_da_rejeicao,
        "segundos": round(segundos, 2),
        "tokens_de_entrada": execucao.geracao.tokens_de_entrada,
        "tokens_de_saida": execucao.geracao.tokens_de_saida,
        "fidelidade": None,
        "contextos": [t.texto for t in execucao.trechos],
    }


def avaliar(
    perguntas: list[Pergunta],
    linhas: list[Any],
    responder: Responder,
    intervalo: float,
    gravar: Callable[[], None],
) -> None:
    """Responde só o que falta e grava a cada resposta, para uma parada não perder nada."""
    prontas = {linha["id"] for linha in linhas}
    for pergunta in perguntas:
        if pergunta.id in prontas:
            continue
        linhas.append(perguntar(pergunta, responder))
        gravar()
        print(f"  respostas: {len(linhas)}/{len(perguntas)}", flush=True)
        time.sleep(intervalo)


def falta_nota(linha: dict[str, Any]) -> bool:
    return (
        bool(linha.get("encontrou")) and linha["fidelidade"] is None and not linha.get("sem_nota")
    )


async def medir_fidelidade(
    linhas: list[Any], juiz: "Faithfulness", intervalo: float, gravar: Callable[[], None]
) -> None:
    """Fidelidade: parte das afirmações da resposta que os trechos sustentam. Ignora recusas."""
    faltam = [linha for linha in linhas if falta_nota(linha)]
    falhas_seguidas = 0
    for posicao, linha in enumerate(faltam, start=1):
        try:
            nota = await juiz.ascore(linha["pergunta"], linha["resposta"], linha["contextos"])
        except Exception as erro:  # uma falha do juiz não pode perder as outras notas
            print(f"  sem nota para a pergunta {linha['id']}: {resumir_erro(erro)}")
            falhas_seguidas += 1
            if falhas_seguidas == FALHAS_SEGUIDAS_DO_JUIZ:
                raise AvaliacaoInterrompida("o juiz falhou várias vezes seguidas") from erro
        else:
            falhas_seguidas = 0
            if math.isnan(nota.value):
                linha["sem_nota"] = "o juiz não achou afirmações na resposta"
            else:
                linha["fidelidade"] = round(nota.value, 3)
            gravar()
            print(f"  fidelidade: {posicao}/{len(faltam)}", flush=True)
        await asyncio.sleep(2 * intervalo)  # cada nota faz duas chamadas


def resumir_erro(erro: Exception) -> str:
    return f"{type(erro).__name__}: {str(erro)[:300]}"


def resumir(linhas: list[Any], modelo: str) -> dict[str, Any]:
    """Uma falha do modelo conta no total, mas nunca como acerto nem como recusa correta."""
    validas = [x for x in linhas if not x.get("erro")]
    com_resposta = [x for x in validas if x["esperado"]]
    sem_resposta = [x for x in validas if not x["esperado"]]
    total_com = sum(bool(x["esperado"]) for x in linhas)
    total_sem = len(linhas) - total_com
    notas = [x["fidelidade"] for x in validas if x["fidelidade"] is not None]
    custos = []
    if modelo in PRECOS:  # modelo sem preço cadastrado fica sem custo
        entrada, saida = PRECOS[modelo]
        custos = [
            (x["tokens_de_entrada"] * entrada + x["tokens_de_saida"] * saida) / 1e6 for x in validas
        ]
    citaram = sum(x["citou_o_artigo_esperado"] for x in com_resposta)
    return {
        "falhas_do_modelo": len(linhas) - len(validas),
        "recusas_corretas": f"{sum(not x['encontrou'] for x in sem_resposta)}/{total_sem}",
        "respondidas": f"{sum(x['encontrou'] for x in com_resposta)}/{total_com}",
        "citou_o_artigo_esperado": f"{citaram}/{total_com}",
        "rejeitadas_na_conferencia": sum(x["motivo_da_rejeicao"] is not None for x in validas),
        "fidelidade_media": round(mean(notas), 3) if notas else None,
        "respostas_com_fidelidade": len(notas),
        "tempo_mediano_s": median(x["segundos"] for x in validas) if validas else None,
        "custo_medio_usd": round(mean(custos), 6) if custos else None,
    }


def executar(
    orquestracao: str, conexao: Conexao, intervalo: float, com_fidelidade: bool, recomecar: bool
) -> None:
    perguntas = carregar_perguntas()
    responder = criar_responder(orquestracao, conexao)
    identidade = identificar(orquestracao)
    linhas = [] if recomecar else carregar_linhas(identidade, perguntas)
    print(f"{orquestracao}: {len(linhas)} de {len(perguntas)} respostas já estavam prontas")

    def gravar() -> None:
        linhas.sort(key=lambda linha: linha["id"])
        notas = com_fidelidade or any(x.get("fidelidade") is not None for x in linhas)
        conteudo = {
            "data": date.today().isoformat(),
            **identidade,
            "juiz": settings.modelo_de_resposta if notas else None,
            "completa": len(linhas) == len(perguntas)
            and not any(x.get("erro") or (notas and falta_nota(x)) for x in linhas),
            "resumo": resumir(linhas, settings.modelo_de_resposta),
            "linhas": linhas,
        }
        salvar(nome_do_arquivo(orquestracao), conteudo)

    if len(linhas) < len(perguntas):
        # A primeira busca carrega os modelos locais e não entra no tempo.
        buscar(conexao, criar_embeddings(TENTATIVAS), "aquecimento")
        try:
            avaliar(perguntas, linhas, responder, intervalo, gravar)
        except (psycopg.Error, LeisNaoCarregadas):
            raise
        except Exception as erro:  # cota, chave recusada ou rede: cada biblioteca tem o seu erro
            raise AvaliacaoInterrompida(resumir_erro(erro)) from erro
        marcar_amostra(linhas)
        gravar()
    if com_fidelidade and any(falta_nota(x) for x in linhas):
        asyncio.run(medir_fidelidade(linhas, criar_juiz(), intervalo, gravar))

    for nome, valor in resumir(linhas, settings.modelo_de_resposta).items():
        print(f"  {nome}: {valor}")
    print(f"  arquivo: avaliacao/resultados/{nome_do_arquivo(orquestracao)}.json")
    if any(x.get("erro") or (com_fidelidade and falta_nota(x)) for x in linhas):
        raise AvaliacaoInterrompida("algumas respostas ou notas falharam")


def marcar_amostra(linhas: list[Any]) -> None:
    """Escolhe as respostas para revisão manual, sem apagar uma revisão já feita."""
    respondidas = [x for x in linhas if x.get("encontrou")]
    if not any("revisao_humana" in x for x in respondidas):
        for linha in respondidas[:: max(1, len(respondidas) // AMOSTRA_PARA_REVISAO)]:
            linha["revisao_humana"] = "pendente"


def main(argumentos: list[str] | None = None) -> None:
    leitor = argparse.ArgumentParser(description="Avalia as respostas com o Gemini.")
    leitor.add_argument("--orquestracao", choices=["sdk", "langchain", "ambas"], default="ambas")
    leitor.add_argument("--sem-fidelidade", action="store_true", help="não chama o Ragas")
    leitor.add_argument(
        "--intervalo", type=float, default=INTERVALO, help="pausa por chamada ao Gemini, em s"
    )
    leitor.add_argument("--recomecar", action="store_true", help="descarta as respostas prontas")
    opcoes = leitor.parse_args(argumentos)
    if settings.gemini_url:
        print("ENSAIO com servidor simulado: os números não medem o Gemini.")

    ambas = opcoes.orquestracao == "ambas"
    with erros_claros(), conectar() as conexao:
        for orquestracao in ["sdk", "langchain"] if ambas else [opcoes.orquestracao]:
            # Na comparação, a fidelidade fica só com o SDK, que é o caminho usado pela API.
            com_fidelidade = not opcoes.sem_fidelidade and not (
                ambas and orquestracao == "langchain"
            )
            try:
                executar(orquestracao, conexao, opcoes.intervalo, com_fidelidade, opcoes.recomecar)
            except AvaliacaoInterrompida as erro:
                raise SystemExit(
                    f"Avaliação incompleta: {erro}\n"
                    "O que terminou está salvo. Rode de novo, sem --recomecar, para continuar.\n"
                    "Se foi a cota diária, espere: ela renova à meia-noite no horário do Pacífico."
                ) from erro


if __name__ == "__main__":
    main()
