from fastapi import FastAPI

app = FastAPI(title="consulta-legal")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
