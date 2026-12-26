"""Troca erros esperados por uma mensagem curta nos programas de linha de comando."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from google.genai.errors import APIError

from consulta_legal.banco import LeisNaoCarregadas
from consulta_legal.gemini import ChaveAusente


@contextmanager
def erros_claros() -> Iterator[None]:
    try:
        yield
    except (ChaveAusente, LeisNaoCarregadas) as erro:
        raise SystemExit(str(erro)) from erro
    except APIError as erro:
        raise SystemExit(
            f"O Gemini recusou o pedido ({erro.code}): {erro.message}\n"
            "O que já foi gravado continua valendo. Para seguir, rode o mesmo comando de novo."
        ) from erro
    except psycopg.errors.UndefinedTable as erro:
        raise SystemExit(str(LeisNaoCarregadas())) from erro
    except psycopg.OperationalError as erro:
        raise SystemExit("Banco de dados fora do ar. Rode: docker compose up -d --wait") from erro
