# consulta-legal

Perguntas e respostas sobre leis brasileiras, com citações e avaliação

Em desenvolvimento. O plano está em [docs/spec.md](docs/spec.md).

## Como rodar

```powershell
uv sync
Copy-Item .env.example .env
uv run fastapi dev src/consulta_legal/main.py --port 8002
```

## Qualidade

```powershell
uv run pytest
uv run ruff check .
uv run mypy
```
