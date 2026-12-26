from pathlib import Path

import pytest

from consulta_legal.coleta import LEIS, carregar_artigos, coletar


def test_formato_inesperado_do_site_nao_apaga_os_dados(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="só 0 artigos"):
        coletar(LEIS["CDC"], "<p>Página em manutenção", tmp_path)
    assert not list(tmp_path.iterdir())


def test_dados_coletados_tem_todos_os_artigos() -> None:
    artigos = carregar_artigos()
    chaves = {(a.lei, a.numero) for a in artigos}
    assert len(chaves) == len(artigos)
    assert {("CDC", str(n)) for n in range(1, 120)} <= chaves
    assert {("CLT", str(n)) for n in range(1, 923)} <= chaves


def test_artigo_49_do_cdc_completo_e_com_link_oficial() -> None:
    artigo = next(a for a in carregar_artigos() if (a.lei, a.numero) == ("CDC", "49"))
    assert "prazo de 7 dias" in artigo.texto
    assert "Parágrafo único" in artigo.texto
    assert artigo.link.startswith("https://www.planalto.gov.br/")
