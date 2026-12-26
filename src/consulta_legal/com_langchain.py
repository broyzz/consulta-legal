"""O mesmo caminho de `resposta.responder`, montado como uma cadeia do LangChain.

Existe para comparar as duas formas. A API usa a versão com o SDK direto.
"""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda, RunnablePassthrough
from langchain_google_genai import ChatGoogleGenerativeAI

from consulta_legal.banco import Conexao
from consulta_legal.busca import ModoDeBusca, buscar
from consulta_legal.config import settings
from consulta_legal.embeddings import Embeddings
from consulta_legal.gemini import LIMITE_DE_ESPERA_EM_SEGUNDOS
from consulta_legal.resposta import (
    INSTRUCOES,
    Execucao,
    Geracao,
    LeisNaoCarregadas,
    RespostaDoModelo,
    RespostaInvalida,
    conferir,
    montar_mensagem,
)


def criar_chat(tentativas: int = 1) -> BaseChatModel:
    return ChatGoogleGenerativeAI(
        model=settings.modelo_de_resposta,
        api_key=settings.gemini_api_key,
        timeout=LIMITE_DE_ESPERA_EM_SEGUNDOS,
        max_retries=tentativas,
    )


def criar_cadeia(
    conexao: Conexao,
    embeddings: Embeddings,
    chat: BaseChatModel,
    modo: ModoDeBusca = ModoDeBusca.RERANKING,
) -> Runnable[dict[str, Any], Execucao]:
    """Recebe {"pergunta": ..., "lei": ...}, busca os trechos, gera e confere a resposta."""

    def recuperar(entrada: dict[str, Any]) -> Any:
        trechos = buscar(conexao, embeddings, entrada["pergunta"], entrada.get("lei"), modo)
        if not trechos:
            raise LeisNaoCarregadas
        return trechos

    def escrever_mensagem(dados: dict[str, Any]) -> dict[str, str]:
        return {"mensagem": montar_mensagem(dados["pergunta"], dados["trechos"])}

    def finalizar(dados: dict[str, Any]) -> Execucao:
        saida = dados["saida"]
        if saida["parsed"] is None:
            raise RespostaInvalida("O modelo não devolveu o JSON combinado")
        uso = saida["raw"].usage_metadata or {}
        geracao = Geracao(saida["parsed"], uso.get("input_tokens", 0), uso.get("output_tokens", 0))
        return Execucao(dados["trechos"], geracao, conferir(geracao.conteudo, dados["trechos"]))

    prompt = ChatPromptTemplate([SystemMessage(INSTRUCOES), ("human", "{mensagem}")])
    gerar = chat.with_structured_output(RespostaDoModelo, include_raw=True)
    return (
        RunnablePassthrough.assign(trechos=RunnableLambda(recuperar))
        | RunnablePassthrough.assign(saida=RunnableLambda(escrever_mensagem) | prompt | gerar)
        | RunnableLambda(finalizar)
    )
