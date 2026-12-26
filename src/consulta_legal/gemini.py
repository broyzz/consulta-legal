"""Cliente do Gemini, usado pelos embeddings e pelas respostas."""

from google import genai
from google.genai import types

from consulta_legal.config import settings

LIMITE_DE_ESPERA_EM_SEGUNDOS = 60


class ChaveAusente(RuntimeError):
    pass


def criar_cliente(tentativas: int = 1) -> genai.Client:
    """Só a ingestão e a avaliação tentam de novo; na API, repetir passaria dos 60 segundos."""
    chave = settings.gemini_api_key.get_secret_value()
    if not chave:
        raise ChaveAusente("Defina GEMINI_API_KEY no arquivo .env")
    return genai.Client(
        api_key=chave,
        http_options=types.HttpOptions(
            timeout=LIMITE_DE_ESPERA_EM_SEGUNDOS * 1000,
            retry_options=types.HttpRetryOptions(attempts=tentativas),
        ),
    )
