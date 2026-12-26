import pytest
from conftest import EmbeddingsFalsos

from consulta_legal.banco import Conexao
from consulta_legal.busca import ModoDeBusca, TrechoEncontrado, buscar, buscar_por_palavra, combinar
from consulta_legal.divisao import Trecho
from consulta_legal.ingestao import gravar_trechos, gravar_vetores


def trecho(lei: str, artigo: str, texto: str) -> Trecho:
    return Trecho(f"{lei}-art-{artigo}".lower(), lei, artigo, 1, "Contexto", texto, "link")


@pytest.fixture
def leis(banco_vazio: Conexao) -> Conexao:
    trechos = [
        trecho("CDC", "7", "Regra sobre produto."),
        trecho("CDC", "49", "O consumidor pode desistir da compra."),
        trecho("CDC", "50", "O consumidor pode pedir garantia."),
        trecho("CLT", "7", "Regra sobre salário."),
        trecho("CLT", "129", "O empregado pode tirar férias."),
        trecho("CLT", "192", "O adicional de insalubridade é devido."),
    ]
    gravar_trechos(banco_vazio, trechos)
    gravar_vetores(banco_vazio, EmbeddingsFalsos())
    return banco_vazio


def ids(trechos: list[TrechoEncontrado]) -> list[str]:
    return [t.id for t in trechos]


@pytest.mark.parametrize("modo", [ModoDeBusca.SIMPLES, ModoDeBusca.HIBRIDA])
def test_filtro_por_lei(leis: Conexao, modo: ModoDeBusca) -> None:
    encontrados = buscar(leis, EmbeddingsFalsos(), "posso tirar férias?", lei="CDC", modo=modo)
    assert encontrados
    assert {t.lei for t in encontrados} == {"CDC"}


def test_busca_por_palavra_da_mais_peso_a_palavras_raras(leis: Conexao) -> None:
    encontrados = buscar_por_palavra(leis, "pode ter insalubridade", None, 5)
    assert encontrados[0].id == "clt-art-192"


def test_busca_por_palavra_ignora_pergunta_sem_termos(leis: Conexao) -> None:
    assert buscar_por_palavra(leis, "??? & | !", None, 5) == []


@pytest.mark.parametrize(
    ("pergunta", "lei", "esperados"),
    [
        ("o que diz o artigo 7 do CDC", None, ["cdc-art-7"]),
        ("o que diz o art. 7º da clt?", None, ["clt-art-7"]),
        ("explique o artigo 7", "CLT", ["clt-art-7"]),
        ("explique o artigo 7", None, ["cdc-art-7", "clt-art-7"]),
    ],
)
def test_artigo_pedido_vem_primeiro(
    leis: Conexao, pergunta: str, lei: str | None, esperados: list[str]
) -> None:
    encontrados = ids(buscar(leis, EmbeddingsFalsos(), pergunta, lei, ModoDeBusca.HIBRIDA))
    assert encontrados[: len(esperados)] == esperados
    assert len(encontrados) == len(set(encontrados))


def test_combinar_favorece_quem_aparece_nas_duas_listas() -> None:
    a, b, c = (TrechoEncontrado(nome, "CDC", nome, "", "", "") for nome in "abc")
    assert combinar([a, b], [c, b]) == [b, a, c]
