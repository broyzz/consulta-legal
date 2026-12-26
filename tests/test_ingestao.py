from dataclasses import replace

from conftest import EmbeddingsFalsos

from consulta_legal.banco import Conexao
from consulta_legal.divisao import Trecho
from consulta_legal.ingestao import gravar_trechos, gravar_vetores

UM = Trecho("cdc-art-1", "CDC", "1", 1, "TÍTULO I", "Art. 1º Produto.", "https://exemplo")
DOIS = replace(UM, id="cdc-art-2", artigo="2", texto="Art. 2º Salário.")


def contar(conexao: Conexao) -> tuple[int, int]:
    linha = conexao.execute(
        "SELECT (SELECT count(*) FROM trechos), (SELECT count(*) FROM vetores)"
    ).fetchone()
    assert linha
    return linha[0], linha[1]


def test_segunda_ingestao_nao_duplica_nem_recalcula(banco_vazio: Conexao) -> None:
    embeddings = EmbeddingsFalsos()
    for _ in range(2):
        gravar_trechos(banco_vazio, [UM, DOIS])
        gravar_vetores(banco_vazio, embeddings)
    assert contar(banco_vazio) == (2, 2)
    assert embeddings.textos_calculados == 2


def test_texto_alterado_ganha_vetor_novo(banco_vazio: Conexao) -> None:
    embeddings = EmbeddingsFalsos()
    gravar_trechos(banco_vazio, [UM, DOIS])
    gravar_vetores(banco_vazio, embeddings)
    gravar_trechos(banco_vazio, [replace(UM, texto="Art. 1º Férias."), DOIS])
    assert gravar_vetores(banco_vazio, embeddings) == 1
    assert contar(banco_vazio) == (2, 2)


def test_trecho_que_saiu_da_lei_e_removido(banco_vazio: Conexao) -> None:
    gravar_trechos(banco_vazio, [UM, DOIS])
    gravar_vetores(banco_vazio, EmbeddingsFalsos())
    gravar_trechos(banco_vazio, [UM])
    assert contar(banco_vazio) == (1, 1)
