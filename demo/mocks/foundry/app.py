import json
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

if __package__:
    from .bank_chat import ChatError, Conversation, Proposal, decide
else:  # uvicorn app:app --app-dir demo/mocks/foundry
    from bank_chat import ChatError, Conversation, Proposal, decide

app = FastAPI(title="Foundry simulado")
GUIDANCE = json.loads(
    (Path(__file__).with_name("data") / "guidance.json").read_text(encoding="utf-8")
)


def error_response(code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, "type": "invalid_request_error"}},
        status_code=400,
    )


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(
        "invalid_request",
        "Revisa el modelo, los mensajes y las herramientas de la solicitud.",
    )


@app.get("/health")
@app.head("/health", include_in_schema=False)
async def health() -> dict:
    return {"service": "foundry", "status": "ok"}


@app.post("/openai/v1/chat/completions", operation_id="create_chat_completion")
async def chat_completion(chat: Conversation) -> JSONResponse:
    try:
        decision = decide(chat, GUIDANCE)
    except ChatError as exc:
        return error_response(exc.code, str(exc))
    if isinstance(decision, Proposal):
        reason = "tool_calls"
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call-{uuid4().hex}",
                    "type": "function",
                    "function": {
                        "name": decision.name,
                        "arguments": json.dumps(decision.arguments, ensure_ascii=False),
                    },
                }
            ],
        }
    else:
        reason = "stop"
        message = {"role": "assistant", "content": decision}
    return JSONResponse(
        {
            "id": f"chatcmpl-{uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": chat.model,
            "choices": [{"index": 0, "message": message, "finish_reason": reason}],
        }
    )
