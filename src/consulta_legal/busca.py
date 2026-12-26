"""Encontra os trechos da lei mais próximos de uma pergunta.

Uso: python -m consulta_legal.busca "posso desistir de uma compra?" --lei CDC
"""

import argparse
from dataclasses import dataclass

from consulta_legal.banco import Conexao, conectar
from consulta_legal.embeddings import Embeddings, criar_embeddings

LIMITE_DE_TRECHOS = 5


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


def buscar(
    conexao: Conexao,
    embeddings: Embeddings,
    pergunta: str,
    lei: str | None = None,
    limite: int = LIMITE_DE_TRECHOS,
) -> list[TrechoEncontrado]:
    return buscar_por_sentido(conexao, embeddings, pergunta, lei, limite)


def main() -> None:
    leitor = argparse.ArgumentParser(description="Busca trechos das leis, sem gerar resposta.")
    leitor.add_argument("pergunta")
    leitor.add_argument("--lei", choices=["CDC", "CLT"])
    opcoes = leitor.parse_args()
    with conectar() as conexao:
        for trecho in buscar(conexao, criar_embeddings(), opcoes.pergunta, opcoes.lei):
            print(f"[{trecho.id}] {trecho.texto[:150]}\n")


if __name__ == "__main__":
    main()
