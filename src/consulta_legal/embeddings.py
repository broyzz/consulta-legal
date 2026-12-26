"""Transforma textos em vetores, com o Gemini ou com um modelo local."""

from functools import cache
from typing import Protocol

import numpy as np
from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType
from google import genai
from google.genai import types

from consulta_legal.config import settings
from consulta_legal.gemini import RespostaInvalida, criar_cliente

Vetor = np.ndarray


class Embeddings(Protocol):
    modelo: str

    def documentos(self, textos: list[str]) -> list[Vetor]: ...

    def consulta(self, texto: str) -> Vetor: ...


class EmbeddingsGemini:
    """O gemini-embedding-2 recebe a tarefa no próprio texto, e não em `task_type`."""

    DIMENSOES = 768

    def __init__(self, cliente: genai.Client, nome: str) -> None:
        self.cliente = cliente
        self.nome = nome
        self.modelo = f"{nome}-{self.DIMENSOES}"

    def documentos(self, textos: list[str]) -> list[Vetor]:
        return self._gerar([f"title: none | text: {texto}" for texto in textos])

    def consulta(self, texto: str) -> Vetor:
        return self._gerar([f"task: search result | query: {texto}"])[0]

    def _gerar(self, textos: list[str]) -> list[Vetor]:
        # Uma lista de strings geraria um único vetor; cada texto precisa do seu `Content`.
        resposta = self.cliente.models.embed_content(
            model=self.nome,
            contents=[types.Content(parts=[types.Part.from_text(text=t)]) for t in textos],
            config=types.EmbedContentConfig(output_dimensionality=self.DIMENSOES),
        )
        vetores = [np.array(e.values, dtype=np.float32) for e in resposta.embeddings or []]
        if len(vetores) != len(textos):
            raise RespostaInvalida(
                f"O Gemini devolveu {len(vetores)} vetores para {len(textos)} textos"
            )
        return vetores


class EmbeddingsLocal:
    modelo = "intfloat/multilingual-e5-small"

    def __init__(self) -> None:
        if self.modelo not in {m["model"] for m in TextEmbedding.list_supported_models()}:
            TextEmbedding.add_custom_model(
                model=self.modelo,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=self.modelo),
                dim=384,
                model_file="onnx/model.onnx",
            )
        self.gerador = TextEmbedding(self.modelo)

    def documentos(self, textos: list[str]) -> list[Vetor]:
        return list(self.gerador.embed([f"passage: {texto}" for texto in textos], batch_size=16))

    def consulta(self, texto: str) -> Vetor:
        return next(iter(self.gerador.embed([f"query: {texto}"])))


@cache
def criar_embeddings(tentativas: int = 1) -> Embeddings:
    if settings.embeddings == "local":
        return EmbeddingsLocal()
    return EmbeddingsGemini(criar_cliente(tentativas), settings.modelo_de_embeddings)
