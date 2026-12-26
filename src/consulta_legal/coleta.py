"""Baixa as leis do site do Planalto e grava os artigos em dados/.

Uso: python -m consulta_legal.coleta
"""

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import httpx2

from consulta_legal.divisao import Artigo, dividir_em_artigos

PASTA_DE_DADOS = Path(__file__).parents[2] / "dados"
SITE = "https://www.planalto.gov.br/ccivil_03"

# Sem estes cabeçalhos o site aceita a conexão, mas não responde.
CABECALHOS = {
    "User-Agent": "Mozilla/5.0 (compatible; consulta-legal/0.1)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "pt-BR,pt;q=0.9",
}


@dataclass(frozen=True)
class Lei:
    sigla: str
    nome: str
    fonte: str
    minimo_de_artigos: int


LEIS = {
    "CDC": Lei(
        "CDC",
        "Código de Defesa do Consumidor (Lei nº 8.078/1990)",
        f"{SITE}/leis/l8078compilado.htm",
        minimo_de_artigos=119,
    ),
    "CLT": Lei(
        "CLT",
        "Consolidação das Leis do Trabalho (Decreto-Lei nº 5.452/1943)",
        f"{SITE}/decreto-lei/del5452compilado.htm",
        minimo_de_artigos=922,
    ),
}


def baixar(lei: Lei) -> str:
    transporte = httpx2.HTTPTransport(retries=3)
    with httpx2.Client(headers=CABECALHOS, timeout=60, transport=transporte) as cliente:
        resposta = cliente.get(lei.fonte)
    resposta.raise_for_status()
    return resposta.content.decode("cp1252")


def coletar(lei: Lei, html: str, pasta: Path = PASTA_DE_DADOS) -> int:
    artigos = dividir_em_artigos(html, lei.sigla, lei.fonte)
    if len(artigos) < lei.minimo_de_artigos:
        raise ValueError(f"{lei.sigla}: só {len(artigos)} artigos. O site mudou de formato?")
    conteudo = {
        "lei": lei.sigla,
        "nome": lei.nome,
        "fonte": lei.fonte,
        "coletado_em": date.today().isoformat(),
        "artigos": [asdict(artigo) for artigo in artigos],
    }
    pasta.mkdir(exist_ok=True)
    arquivo = pasta / f"{lei.sigla.lower()}.json"
    arquivo.write_text(json.dumps(conteudo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return len(artigos)


def carregar_artigos(pasta: Path = PASTA_DE_DADOS) -> list[Artigo]:
    artigos = []
    for sigla in LEIS:
        conteudo = json.loads((pasta / f"{sigla.lower()}.json").read_text(encoding="utf-8"))
        artigos += [Artigo(**artigo) for artigo in conteudo["artigos"]]
    return artigos


if __name__ == "__main__":
    for lei in LEIS.values():
        print(f"{lei.sigla}: {coletar(lei, baixar(lei))} artigos")
