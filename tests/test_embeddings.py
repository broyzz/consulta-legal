from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from consulta_legal.embeddings import EmbeddingsGemini
from consulta_legal.gemini import RespostaInvalida


def cliente_que_devolve(quantidade: int) -> MagicMock:
    cliente = MagicMock()
    vetores = [SimpleNamespace(values=[0.1, 0.2])] * quantidade
    cliente.models.embed_content.return_value = SimpleNamespace(embeddings=vetores)
    return cliente


def test_gemini_recebe_um_conteudo_por_texto_com_o_prefixo_da_tarefa() -> None:
    cliente = cliente_que_devolve(2)
    vetores = EmbeddingsGemini(cliente, "gemini-embedding-2").documentos(["a", "b"])
    enviados = cliente.models.embed_content.call_args.kwargs["contents"]
    assert [c.parts[0].text for c in enviados] == ["title: none | text: a", "title: none | text: b"]
    assert len(vetores) == 2


def test_gemini_com_menos_vetores_que_textos_e_erro() -> None:
    embeddings = EmbeddingsGemini(cliente_que_devolve(1), "gemini-embedding-2")
    with pytest.raises(RespostaInvalida, match="1 vetores para 2 textos"):
        embeddings.documentos(["a", "b"])
