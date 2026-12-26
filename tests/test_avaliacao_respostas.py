from typing import Any

from consulta_legal.avaliacao_respostas import resumir


def linha(esperado: list[str], encontrou: bool, **outros: Any) -> dict[str, Any]:
    return {
        "esperado": esperado,
        "encontrou": encontrou,
        "citou_o_artigo_esperado": False,
        "motivo_da_rejeicao": None,
        "fidelidade": None,
        "segundos": 2.0,
        "tokens_de_entrada": 1000,
        "tokens_de_saida": 100,
        **outros,
    }


def test_resumo_das_respostas() -> None:
    linhas = [
        linha(["49"], True, citou_o_artigo_esperado=True, fidelidade=1.0),
        linha(["50"], True, fidelidade=0.5, segundos=4.0),
        linha(["51"], False, motivo_da_rejeicao="nenhuma citação"),
        linha([], False),
        linha([], True),
    ]
    assert resumir(linhas, "gemini-3.5-flash-lite") == {
        "recusas_corretas": "1/2",
        "respondidas": "2/3",
        "citou_o_artigo_esperado": "1/3",
        "rejeitadas_na_conferencia": 1,
        "fidelidade_media": 0.75,
        "respostas_com_fidelidade": 2,
        "tempo_mediano_s": 2.0,
        "custo_medio_usd": 0.00055,
    }


def test_modelo_sem_preco_conhecido_nao_ganha_custo_inventado() -> None:
    assert resumir([linha(["1"], True), linha([], False)], "outro")["custo_medio_usd"] is None
