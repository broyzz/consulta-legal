"""Dá nota para cada par (pergunta, trecho) com um modelo local e multilíngue."""

from functools import cache

from fastembed.common.model_description import ModelSource
from fastembed.rerank.cross_encoder import TextCrossEncoder

MODELO = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


@cache
def _carregar() -> TextCrossEncoder:
    TextCrossEncoder.add_custom_model(
        MODELO,
        sources=ModelSource(hf=MODELO),
        model_file="onnx/model_quint8_avx2.onnx",  # versão compacta: 118 MB em vez de 470 MB
    )
    return TextCrossEncoder(MODELO)


def pontuar(pergunta: str, textos: list[str]) -> list[float]:
    # Um trecho por vez: a versão compacta calcula a escala dos números pelo lote inteiro. Com lotes
    # maiores, a nota de um trecho mudava conforme os vizinhos, e os trechos trocavam de posição.
    return list(_carregar().rerank(pergunta, textos, batch_size=1))
