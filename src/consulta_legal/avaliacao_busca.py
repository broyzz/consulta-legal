"""Mede com que frequência o artigo certo aparece entre os primeiros resultados.

Uso: python -m consulta_legal.avaliacao_busca
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from typing import Any

from consulta_legal.banco import conectar
from consulta_legal.busca import ModoDeBusca, buscar
from consulta_legal.embeddings import criar_embeddings
from consulta_legal.linha_de_comando import erros_claros

PASTA = Path(__file__).parents[2] / "avaliacao"


@dataclass(frozen=True)
class Pergunta:
    id: int
    pergunta: str
    lei: str | None
    artigos: list[str]
    evidencia: str | None


def carregar_perguntas() -> list[Pergunta]:
    conteudo = json.loads((PASTA / "perguntas.json").read_text(encoding="utf-8"))
    return [Pergunta(**item) for item in conteudo["perguntas"]]


def posicao_do_artigo(encontrados: list[tuple[str, str]], pergunta: Pergunta) -> int | None:
    """Posição, a partir de 1, do primeiro trecho de um artigo esperado."""
    for posicao, (lei, artigo) in enumerate(encontrados, start=1):
        if lei == pergunta.lei and artigo in pergunta.artigos:
            return posicao
    return None


def resumir(posicoes: list[int | None], tempos: list[float]) -> dict[str, float]:
    return {
        "acerto_1": mean(p == 1 for p in posicoes),
        "acerto_5": mean(p is not None for p in posicoes),
        "mrr_5": round(mean(1 / p if p else 0 for p in posicoes), 3),
        "tempo_mediano_ms": round(median(tempos) * 1000),
    }


def salvar(nome: str, conteudo: dict[str, Any]) -> None:
    pasta = PASTA / "resultados"
    pasta.mkdir(exist_ok=True)
    texto = json.dumps(conteudo, ensure_ascii=False, indent=1)
    # A troca é de uma vez: interromper o programa no meio não corrompe o resultado anterior.
    temporario = pasta / f"{nome}.tmp"
    temporario.write_text(texto + "\n", encoding="utf-8")
    temporario.replace(pasta / f"{nome}.json")


def main() -> None:
    perguntas = [p for p in carregar_perguntas() if p.artigos]
    resultados, posicoes = {}, {}
    with erros_claros(), conectar() as conexao:
        embeddings = criar_embeddings(tentativas=8)
        for modo in ModoDeBusca:
            # A primeira busca carrega o modelo e não entra no tempo.
            buscar(conexao, embeddings, "aquecimento", modo=modo)
            encontradas, tempos = [], []
            for pergunta in perguntas:
                inicio = perf_counter()
                trechos = buscar(conexao, embeddings, pergunta.pergunta, modo=modo)
                tempos.append(perf_counter() - inicio)
                encontradas.append(
                    posicao_do_artigo([(t.lei, t.artigo) for t in trechos], pergunta)
                )
            resultados[modo.value] = resumir(encontradas, tempos)
            posicoes[modo.value] = {
                p.id: posicao for p, posicao in zip(perguntas, encontradas, strict=True)
            }
            erros = [id_ for id_, posicao in posicoes[modo.value].items() if posicao is None]
            print(f"{modo.value}: {resultados[modo.value]} fora dos 5: {erros}")
    nome = embeddings.modelo.split("/")[-1]
    salvar(
        f"busca-{nome}",
        {
            "data": date.today().isoformat(),
            "embeddings": embeddings.modelo,
            "perguntas": len(perguntas),
            "resultados": resultados,
            "posicoes": posicoes,
        },
    )


if __name__ == "__main__":
    main()
