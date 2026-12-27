import pytest

from consulta_legal import reranking


class RerankerDependenteDoLote:
    """Imita a versão compacta do modelo: a nota de um texto muda com o tamanho do lote."""

    def rerank(self, pergunta: str, textos: list[str], batch_size: int) -> list[float]:
        notas = []
        for inicio in range(0, len(textos), batch_size):
            lote = textos[inicio : inicio + batch_size]
            notas += [len(texto) / max(map(len, lote)) + len(texto) for texto in lote]
        return notas


def test_a_nota_de_um_trecho_nao_depende_dos_outros(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reranking, "_carregar", RerankerDependenteDoLote)

    juntos = reranking.pontuar("férias", ["curto", "um texto bem maior"])
    sozinho = reranking.pontuar("férias", ["curto"])

    assert juntos[0] == sozinho[0]
