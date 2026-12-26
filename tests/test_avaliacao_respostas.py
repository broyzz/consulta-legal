"""Roda o comando da avaliação inteiro: SDK, LangChain e Ragas reais, com o Gemini simulado."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import EmbeddingsFalsos
from gemini_falso import GeminiFalso
from pydantic import SecretStr

from consulta_legal import avaliacao_busca, avaliacao_respostas
from consulta_legal.avaliacao_busca import Pergunta
from consulta_legal.avaliacao_respostas import main, resumir
from consulta_legal.banco import Conexao
from consulta_legal.config import settings
from consulta_legal.divisao import Trecho
from consulta_legal.ingestao import gravar_trechos, gravar_vetores

PERGUNTAS = [
    Pergunta(1, "Posso desistir da compra do produto?", "CDC", ["49"], None),
    Pergunta(2, "Quando recebo o salário?", "CLT", ["459"], None),
    Pergunta(3, "Qual a capital da França?", None, [], None),
]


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
        "falhas_do_modelo": 0,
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


def test_falha_do_modelo_nao_conta_como_recusa_correta() -> None:
    resumo = resumir([{"esperado": [], "erro": "x"}, linha([], False)], "outro")
    assert (resumo["recusas_corretas"], resumo["falhas_do_modelo"]) == ("1/2", 1)


@pytest.fixture
def pasta(
    tmp_path: Path,
    banco_vazio: Conexao,
    url_teste: str,
    gemini_falso: GeminiFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    trechos = [
        Trecho("cdc-art-49", "CDC", "49", 1, "", "Art. 49. Pode desistir do produto.", "l1"),
        Trecho("clt-art-459", "CLT", "459", 1, "", "Art. 459. O salário é mensal.", "l2"),
    ]
    gravar_trechos(banco_vazio, trechos)
    gravar_vetores(banco_vazio, EmbeddingsFalsos())
    monkeypatch.setattr(settings, "database_url", SecretStr(url_teste))
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("falsa"))
    monkeypatch.setattr(settings, "gemini_url", gemini_falso.url)
    monkeypatch.setattr("consulta_legal.busca.pontuar", lambda _, textos: [0.0] * len(textos))
    monkeypatch.setattr(avaliacao_busca, "PASTA", tmp_path)
    monkeypatch.setattr(avaliacao_respostas, "PASTA", tmp_path)
    monkeypatch.setattr(avaliacao_respostas, "TENTATIVAS", 1)
    monkeypatch.setattr(avaliacao_respostas, "carregar_perguntas", lambda: PERGUNTAS)
    monkeypatch.setattr(avaliacao_respostas, "criar_embeddings", lambda _: EmbeddingsFalsos())
    avaliacao_respostas.criar_modelo.cache_clear()  # o endereço muda a cada teste
    return tmp_path / "resultados"


def ler(pasta: Path, orquestracao: str) -> dict[str, Any]:
    arquivo = pasta / f"simulado-respostas-{orquestracao}.json"
    conteudo: dict[str, Any] = json.loads(arquivo.read_text(encoding="utf-8"))
    return conteudo


def test_um_comando_avalia_as_duas_orquestracoes(pasta: Path, gemini_falso: GeminiFalso) -> None:
    main(["--intervalo", "0"])
    sdk, langchain = ler(pasta, "sdk"), ler(pasta, "langchain")
    assert sdk["completa"] and langchain["completa"]
    assert sdk["servidor"] == "simulado"
    assert sdk["resumo"]["recusas_corretas"] == "1/1"
    assert sdk["resumo"]["citou_o_artigo_esperado"] == "2/2"
    assert sdk["resumo"]["respostas_com_fidelidade"] == 2
    assert sdk["resumo"]["fidelidade_media"] == 1.0
    assert (langchain["juiz"], langchain["resumo"]["respondidas"]) == (None, "2/2")
    assert len(gemini_falso.pedidos) == 3 + 2 * 2 + 3

    main(["--intervalo", "0"])
    assert len(gemini_falso.pedidos) == 10, "o que está pronto não é pago de novo"


@pytest.mark.parametrize("limite", [2, 3, 5], ids=["nas-respostas", "no-juiz", "entre-as-notas"])
def test_cota_esgotada_para_e_depois_continua(
    pasta: Path, gemini_falso: GeminiFalso, limite: int
) -> None:
    gemini_falso.limite = limite
    with pytest.raises(SystemExit, match="Rode de novo"):
        main(["--intervalo", "0", "--orquestracao", "sdk"])
    parcial = ler(pasta, "sdk")
    assert not parcial["completa"]
    assert len(parcial["linhas"]) == min(limite, 3)

    gemini_falso.limite = None
    gemini_falso.pedidos.clear()
    main(["--intervalo", "0", "--orquestracao", "sdk"])
    assert ler(pasta, "sdk")["completa"]
    assert len(gemini_falso.pedidos) == 7 - limite


@pytest.mark.parametrize("orquestracao", ["sdk", "langchain"])
def test_resposta_fora_do_formato_e_refeita(
    pasta: Path, gemini_falso: GeminiFalso, orquestracao: str
) -> None:
    opcoes = ["--intervalo", "0", "--orquestracao", orquestracao, "--sem-fidelidade"]
    gemini_falso.conteudo = "isto não é JSON"
    with pytest.raises(SystemExit, match="falharam"):
        main(opcoes)
    assert ler(pasta, orquestracao)["resumo"]["falhas_do_modelo"] == 3
    gemini_falso.conteudo = None
    main(opcoes)
    assert ler(pasta, orquestracao)["resumo"]["falhas_do_modelo"] == 0


def test_revisao_humana_sobrevive_a_uma_nova_execucao(pasta: Path) -> None:
    opcoes = ["--intervalo", "0", "--orquestracao", "sdk"]
    main([*opcoes, "--sem-fidelidade"])
    arquivo = pasta / "simulado-respostas-sdk.json"
    arquivo.write_text(arquivo.read_text(encoding="utf-8").replace("pendente", "ok"), "utf-8")
    main(opcoes)
    linhas = ler(pasta, "sdk")["linhas"]
    assert [x.get("revisao_humana") for x in linhas] == ["ok", "ok", None]


def test_sem_chave_avisa_em_uma_linha(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(""))
    with pytest.raises(SystemExit, match="Defina GEMINI_API_KEY"):
        main([])
