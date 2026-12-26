import pytest

from consulta_legal.divisao import Artigo, dividir_em_artigos, dividir_em_trechos, limpar

FONTE = "https://exemplo.gov.br/lei.htm"


def dividir(html: str) -> list[Artigo]:
    return dividir_em_artigos(f"<p align=center>TÍTULO I<p align=center>Geral{html}", "CDC", FONTE)


@pytest.mark.parametrize(
    ("original", "esperado"),
    [
        ("Art. 1o  O\n código", "Art. 1º O código"),
        ("§ 2° e 3 º", "§ 2º e 3º"),
        ("valor ........... 2%", "valor ... 2%"),
    ],
)
def test_limpar(original: str, esperado: str) -> None:
    assert limpar(original) == esperado


def test_separa_artigos_com_paragrafos_e_contexto() -> None:
    artigos = dividir("<p>Art. 1o Um.<p>§ 1o Dois.<p align=center>CAPÍTULO I<p>Art. 2o Três.")
    assert [(a.numero, a.texto) for a in artigos] == [
        ("1", "Art. 1º Um.\n§ 1º Dois."),
        ("2", "Art. 2º Três."),
    ]
    assert artigos[0].contexto == "TÍTULO I Geral"
    assert artigos[1].contexto == "TÍTULO I Geral > CAPÍTULO I"


def test_sufixo_so_vale_colado_ao_numero() -> None:
    artigos = dividir("<p>Art. 58 - A duração normal.<p>Art. 58-A. Tempo parcial.<p>Art. 1.000. X")
    assert [a.numero for a in artigos] == ["58", "58-A", "1000"]


def test_ignora_texto_riscado_mas_mantem_ordinal_riscado() -> None:
    artigos = dividir("<p><strike>Art. 1o Antigo.</strike><p>Art. 1<s>o</s> Novo.")
    assert [a.texto for a in artigos] == ["Art. 1º Novo."]


def test_link_usa_o_nome_exato_da_ancora() -> None:
    artigos = dividir(
        "<p><strike><a name=art1>Art. 1o Antigo.</a></strike>"
        "<p><a name='Art1.'></a>Art. 1o Novo.<p>Art. 2o Sem âncora."
    )
    assert [a.link for a in artigos] == [f"{FONTE}#Art1.", FONTE]


def test_celula_de_tabela_nao_vira_titulo() -> None:
    artigos = dividir(
        "<p>Art. 1o Tabela:</p><table><tr><td><p align=center>0,8%</table><p>Art. 2o Fim."
    )
    assert artigos[0].texto == "Art. 1º Tabela:\n0,8%"
    assert artigos[1].contexto == "TÍTULO I Geral"


def test_para_na_assinatura_da_lei() -> None:
    artigos = dividir("<p>Art. 1o Um.<p>Brasília, 11 de setembro de 1990.<p>Art. 2o Fora.")
    assert [a.numero for a in artigos] == ["1"]


def test_artigo_longo_vira_partes_sem_perder_texto() -> None:
    texto = "\n".join(f"§ {n}º " + "x" * 40 for n in range(1, 6))
    trechos = dividir_em_trechos(Artigo("CLT", "59-A", "TÍTULO I", texto, FONTE), limite=110)
    assert [t.id for t in trechos] == [
        "clt-art-59-a",
        "clt-art-59-a-parte-2",
        "clt-art-59-a-parte-3",
    ]
    assert {t.artigo for t in trechos} == {"59-A"}
    assert "\n".join(t.texto for t in trechos) == texto


def test_texto_para_busca_tem_localizacao_e_nao_tem_notas() -> None:
    artigo = Artigo(
        "CDC", "3", "TÍTULO I", "Art. 3º Regra. (Incluído pela Lei nº 1, de 2000)", FONTE
    )
    trecho = dividir_em_trechos(artigo)[0]
    assert trecho.texto_para_busca == "CDC, artigo 3. TÍTULO I\nArt. 3º Regra."
    assert "Incluído" in trecho.texto
