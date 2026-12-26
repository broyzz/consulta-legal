from consulta_legal.avaliacao_busca import carregar_perguntas, posicao_do_artigo, resumir
from consulta_legal.coleta import carregar_artigos


def test_sao_40_perguntas_com_resposta_e_10_sem() -> None:
    perguntas = carregar_perguntas()
    assert sum(bool(p.artigos) for p in perguntas) == 40
    assert sum(not p.artigos for p in perguntas) == 10
    assert len({p.pergunta for p in perguntas}) == 50


def test_a_evidencia_de_cada_pergunta_esta_no_artigo_indicado() -> None:
    textos = {(a.lei, a.numero): a.texto for a in carregar_artigos()}
    for pergunta in carregar_perguntas():
        for artigo in pergunta.artigos:
            assert pergunta.lei and pergunta.evidencia
            assert pergunta.evidencia in textos[pergunta.lei, artigo], pergunta


def test_metricas_da_busca() -> None:
    pergunta = carregar_perguntas()[0]
    assert posicao_do_artigo([("CLT", "49"), ("CDC", "49")], pergunta) == 2
    assert posicao_do_artigo([("CDC", "50")], pergunta) is None
    resumo = resumir([1, 2, None, 1], [0.1, 0.2, 0.3, 0.2])
    assert resumo == {"acerto_1": 0.5, "acerto_5": 0.75, "mrr_5": 0.625, "tempo_mediano_ms": 200}
