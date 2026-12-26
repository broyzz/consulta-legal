"""Encontra os trechos da lei mais próximos de uma pergunta.

Uso: python -m consulta_legal.busca "posso desistir de uma compra?" --lei CDC
"""

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from consulta_legal.banco import Conexao, LeisNaoCarregadas, conectar
from consulta_legal.embeddings import Embeddings, criar_embeddings
from consulta_legal.linha_de_comando import erros_claros
from consulta_legal.reranking import pontuar

LIMITE_DE_TRECHOS = 5
CANDIDATOS = 20

ARTIGO_PEDIDO = re.compile(r"\bart(?:igo|\.)?\s*(\d[\d.]*)º?(?:-([A-Z]{1,2})\b)?", re.IGNORECASE)


class ModoDeBusca(StrEnum):
    SIMPLES = "simples"
    HIBRIDA = "hibrida"
    RERANKING = "reranking"


@dataclass(frozen=True)
class TrechoEncontrado:
    id: str
    lei: str
    artigo: str
    texto: str
    texto_para_busca: str
    link: str


COLUNAS = "id, lei, artigo, texto, texto_para_busca, link"


def buscar_por_sentido(
    conexao: Conexao, embeddings: Embeddings, pergunta: str, lei: str | None, limite: int
) -> list[TrechoEncontrado]:
    linhas = conexao.execute(
        f"""SELECT {COLUNAS} FROM trechos JOIN vetores ON trecho_id = id
            WHERE modelo = %(modelo)s AND (%(lei)s::text IS NULL OR lei = %(lei)s)
            ORDER BY vetor <=> %(vetor)s, id LIMIT %(limite)s""",
        {
            "modelo": embeddings.modelo,
            "lei": lei,
            "vetor": embeddings.consulta(pergunta),
            "limite": limite,
        },
    )
    return [TrechoEncontrado(*linha) for linha in linhas]


def buscar_por_palavra(
    conexao: Conexao, pergunta: str, lei: str | None, limite: int
) -> list[TrechoEncontrado]:
    """Basta uma palavra em comum. Palavras raras nas leis valem mais (IDF).

    O `ts_rank` sozinho trata "posso" e "insalubridade" como igualmente importantes.
    """
    linhas = conexao.execute(
        f"""WITH termos AS (
                SELECT quote_literal(palavra)::tsquery AS termo
                FROM unnest(tsvector_to_array(to_tsvector('portuguese', %(pergunta)s))) AS palavra
            ), pesos AS (
                SELECT termo, ln((SELECT count(*) FROM trechos)::float / count(*)) AS peso
                FROM termos JOIN trechos ON palavras @@ termo GROUP BY termo
            )
            SELECT {COLUNAS} FROM trechos JOIN pesos ON palavras @@ termo
            WHERE %(lei)s::text IS NULL OR lei = %(lei)s
            GROUP BY id ORDER BY sum(peso * ts_rank(palavras, termo, 1)) DESC, id
            LIMIT %(limite)s""",
        {"pergunta": pergunta, "lei": lei, "limite": limite},
    )
    return [TrechoEncontrado(*linha) for linha in linhas]


def buscar_artigo_pedido(
    conexao: Conexao, pergunta: str, lei: str | None
) -> list[TrechoEncontrado]:
    """Quando a pergunta diz "artigo 49 do CDC", vai direto a ele."""
    artigos = [
        numero.replace(".", "") + (f"-{sufixo.upper()}" if sufixo else "")
        for numero, sufixo in ARTIGO_PEDIDO.findall(pergunta)
    ]
    if not artigos:
        return []
    leis = [lei] if lei else re.findall(r"\b(?:CDC|CLT)\b", pergunta.upper()) or ["CDC", "CLT"]
    linhas = conexao.execute(
        f"""SELECT {COLUNAS} FROM trechos
            WHERE artigo = ANY(%s) AND lei = ANY(%s) ORDER BY parte, id""",
        (artigos, leis),
    )
    return [TrechoEncontrado(*linha) for linha in linhas]


def combinar(*listas: Sequence[TrechoEncontrado]) -> list[TrechoEncontrado]:
    """Reciprocal Rank Fusion: soma 1/(60 + posição), sem comparar notas de escalas diferentes."""
    pontos: dict[TrechoEncontrado, float] = {}
    for lista in listas:
        for posicao, trecho in enumerate(lista, start=1):
            pontos[trecho] = pontos.get(trecho, 0) + 1 / (60 + posicao)
    return sorted(pontos, key=lambda trecho: -pontos[trecho])


def reordenar(pergunta: str, trechos: Sequence[TrechoEncontrado]) -> list[TrechoEncontrado]:
    if not trechos:
        return []
    notas = pontuar(pergunta, [t.texto_para_busca for t in trechos])
    return [t for _, t in sorted(zip(notas, trechos, strict=True), key=lambda par: -par[0])]


def buscar(
    conexao: Conexao,
    embeddings: Embeddings,
    pergunta: str,
    lei: str | None = None,
    modo: ModoDeBusca = ModoDeBusca.RERANKING,
    limite: int = LIMITE_DE_TRECHOS,
) -> list[TrechoEncontrado]:
    simples = modo == ModoDeBusca.SIMPLES
    por_sentido = buscar_por_sentido(
        conexao, embeddings, pergunta, lei, limite if simples else CANDIDATOS
    )
    # Sem vetores do modelo configurado, a busca por palavra esconderia a falta da ingestão.
    if not por_sentido:
        raise LeisNaoCarregadas
    if simples:
        return por_sentido
    candidatos = combinar(
        por_sentido,
        buscar_por_palavra(conexao, pergunta, lei, CANDIDATOS),
    )
    if modo == ModoDeBusca.RERANKING:
        candidatos = reordenar(pergunta, candidatos[:CANDIDATOS])
    pedidos = buscar_artigo_pedido(conexao, pergunta, lei)
    return list(dict.fromkeys(pedidos + candidatos))[:limite]


def main() -> None:
    leitor = argparse.ArgumentParser(description="Busca trechos das leis, sem gerar resposta.")
    leitor.add_argument("pergunta")
    leitor.add_argument("--lei", choices=["CDC", "CLT"])
    leitor.add_argument("--modo", type=ModoDeBusca, choices=list(ModoDeBusca), default="reranking")
    opcoes = leitor.parse_args()
    with erros_claros(), conectar() as conexao:
        for trecho in buscar(conexao, criar_embeddings(), opcoes.pergunta, opcoes.lei, opcoes.modo):
            print(f"[{trecho.id}] {trecho.texto[:150]}\n")


if __name__ == "__main__":
    main()
