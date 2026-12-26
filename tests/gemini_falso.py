"""Servidor HTTP local no formato do Gemini, para exercitar as bibliotecas de verdade.

Também serve para ensaiar a avaliação sem a chave: python tests/gemini_falso.py --porta 8099
"""

import argparse
import contextlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class GeminiFalso:
    def __init__(self, porta: int = 0) -> None:
        self.pedidos: list[dict[str, Any]] = []
        self.conteudo: dict[str, Any] | str | None = None  # None: responde conforme a pergunta
        self.status = 200
        self.espera = 0.0
        self.limite: int | None = None  # depois de tantos pedidos, a cota acaba
        self.trava = threading.Lock()
        falso = self

        class Tratador(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def do_POST(self) -> None:
                pedido = json.loads(self.rfile.read(int(self.headers["content-length"])))
                with falso.trava:
                    falso.pedidos.append(pedido)
                    acabou = falso.limite is not None and len(falso.pedidos) > falso.limite
                time.sleep(falso.espera)
                status = 429 if acabou else falso.status
                corpo = json.dumps(falso.resposta(self.path, pedido, status)).encode()
                with contextlib.suppress(OSError):  # o cliente pode ter desistido
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(corpo)))
                    self.end_headers()
                    self.wfile.write(corpo)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", porta), Tratador)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"

    def resposta(self, caminho: str, pedido: dict[str, Any], status: int) -> dict[str, Any]:
        if status != 200:
            return {"error": {"code": status, "message": "erro", "status": "ERRO"}}
        if caminho.endswith("/openai/chat/completions"):
            return self.resposta_do_juiz(pedido)
        conteudo = self.conteudo
        if conteudo is None:
            conteudo = self.responder_a_pergunta(pedido)
        texto = conteudo if isinstance(conteudo, str) else json.dumps(conteudo)
        return {
            "candidates": [
                {"content": {"role": "model", "parts": [{"text": texto}]}, "finishReason": "STOP"}
            ],
            "usageMetadata": {
                "promptTokenCount": 100,
                "candidatesTokenCount": 20,
                "thoughtsTokenCount": 5,
                "totalTokenCount": 125,
            },
        }

    @staticmethod
    def responder_a_pergunta(pedido: dict[str, Any]) -> dict[str, Any]:
        """Cita o primeiro trecho recebido. Não entende a pergunta: serve só para o ensaio."""
        dados = json.loads(pedido["contents"][0]["parts"][0]["text"])
        if "França" in dados["pergunta"]:
            return {"encontrou": False, "resposta": "", "trechos_citados": []}
        trecho = dados["trechos"][0]
        texto = f"Resposta simulada com base no art. {trecho['artigo']}."
        return {"encontrou": True, "resposta": texto, "trechos_citados": [trecho["id"]]}

    @staticmethod
    def resposta_do_juiz(pedido: dict[str, Any]) -> dict[str, Any]:
        """O Ragas pede primeiro as afirmações e depois o veredito de cada uma."""
        afirmacao = "Afirmação simulada."
        veredito = {"statement": afirmacao, "reason": "simulado", "verdict": 1}
        pede_veredito = "verdict" in json.dumps(pedido["messages"])
        conteudo = {"statements": [veredito if pede_veredito else afirmacao]}
        return {
            "id": "simulado",
            "object": "chat.completion",
            "created": 0,
            "model": pedido["model"],
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(conteudo)},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }


def main() -> None:
    leitor = argparse.ArgumentParser(description="Simula o Gemini nesta máquina.")
    leitor.add_argument("--porta", type=int, default=8099)
    leitor.add_argument("--limite", type=int, help="pedidos aceitos antes de a cota acabar")
    opcoes = leitor.parse_args()
    falso = GeminiFalso(opcoes.porta)
    falso.limite = opcoes.limite
    print(f"Gemini simulado em {falso.url}. Ctrl+C encerra.", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        falso.servidor.serve_forever()


if __name__ == "__main__":
    main()
