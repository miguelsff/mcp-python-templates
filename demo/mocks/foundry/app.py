from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI(title="Foundry simulado")


@app.get("/health")
@app.head("/health", include_in_schema=False)
async def health() -> JSONResponse:
    return JSONResponse({"service": "foundry", "status": "ok"})


@app.post("/openai/v1/chat/completions", status_code=501)
async def chat_completion() -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": "not_implemented",
                "message": "La conversación de Foundry está pendiente.",
            }
        },
        status_code=501,
    )
