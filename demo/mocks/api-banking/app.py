import json
from dataclasses import dataclass, field
from hmac import compare_digest
from os import getenv
from pathlib import Path
from typing import TypedDict, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class BankProfile(TypedDict):
    cards: list[dict[str, str]]
    transactions: list[dict[str, str]]


@dataclass
class BankSession:
    cards: dict[str, dict[str, str]]
    transactions: dict[str, dict[str, str]]
    claims: dict[str, dict[str, str]] = field(default_factory=dict)


class BankError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def resource_not_found() -> BankError:
    return BankError(404, "not_found", "Recurso no encontrado.")


def create_app(token: str, profiles: dict[str, BankProfile]) -> FastAPI:
    app = FastAPI(title="API bancaria simulada")
    sessions: dict[tuple[str, str], BankSession] = {}
    expected = f"Bearer {token}".encode()

    def session_for(request: Request) -> BankSession:
        credential = request.headers.get("Authorization", "").encode()
        if not token or not compare_digest(credential, expected):
            raise BankError(401, "unauthorized", "Credencial de servicio inválida.")
        subject = request.headers.get("X-Demo-Subject")
        session_id = request.headers.get("X-Demo-Session")
        if not subject or not session_id:
            raise BankError(
                400, "invalid_request", "Se requieren el titular y la sesión."
            )

        identity = subject, session_id
        if identity not in sessions:
            profile = profiles.get(subject, {"cards": [], "transactions": []})
            sessions[identity] = BankSession(
                cards={card["card_id"]: card.copy() for card in profile["cards"]},
                transactions={
                    item["transaction_id"]: item for item in profile["transactions"]
                },
            )
        return sessions[identity]

    @app.exception_handler(BankError)
    async def bank_error(_: Request, exception: Exception) -> JSONResponse:
        error = cast(BankError, exception)
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return JSONResponse(
            {"code": error.code, "message": str(error)},
            status_code=error.status,
            headers=headers,
        )

    @app.get("/health")
    @app.head("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        return JSONResponse({"service": "api-banking", "status": "ok"})

    @app.get("/v1/cards", operation_id="list_cards")
    @app.head("/v1/cards", include_in_schema=False)
    async def list_cards(request: Request) -> JSONResponse:
        return JSONResponse({"cards": list(session_for(request).cards.values())})

    @app.get("/v1/transactions", operation_id="list_transactions")
    @app.head("/v1/transactions", include_in_schema=False)
    async def list_transactions(request: Request) -> JSONResponse:
        return JSONResponse(
            {"transactions": list(session_for(request).transactions.values())}
        )

    @app.get("/v1/claims", operation_id="list_claims")
    @app.head("/v1/claims", include_in_schema=False)
    async def list_claims(request: Request) -> JSONResponse:
        return JSONResponse({"claims": list(session_for(request).claims.values())})

    @app.put("/v1/cards/{card_id}/block", operation_id="block_card")
    async def block_card(request: Request, card_id: str) -> JSONResponse:
        session = session_for(request)
        card = session.cards.get(card_id)
        if card is None:
            raise resource_not_found()
        card["status"] = "blocked"
        return JSONResponse(card)

    @app.post(
        "/v1/claims",
        operation_id="create_claim",
        status_code=201,
        responses={200: {"description": "Comprobante de un reclamo ya registrado."}},
    )
    async def create_claim(request: Request) -> JSONResponse:
        session = session_for(request)
        key = request.headers.get("Idempotency-Key")
        if not key:
            raise BankError(
                400, "invalid_request", "Se requiere la clave de idempotencia."
            )
        try:
            body = await request.json()
        except ValueError as error:
            raise BankError(
                400, "invalid_request", "Se requiere un objeto JSON."
            ) from error
        transaction_id = body.get("transaction_id") if isinstance(body, dict) else None
        if (
            not isinstance(transaction_id, str)
            or not transaction_id
            or body.keys() != {"transaction_id"}
        ):
            raise BankError(
                400, "invalid_request", "Se requiere un identificador de cargo válido."
            )
        if transaction_id not in session.transactions:
            raise resource_not_found()

        previous = session.claims.get(key)
        if previous is not None:
            if previous["transaction_id"] != transaction_id:
                raise BankError(
                    409, "idempotency_conflict", "La clave ya corresponde a otro cargo."
                )
            return JSONResponse(previous)

        claim = {
            "claim_id": f"clm-{101 + len(session.claims)}",
            "transaction_id": transaction_id,
            "status": "submitted",
        }
        session.claims[key] = claim
        return JSONResponse(claim, status_code=201)

    return app


data_file = Path(__file__).with_name("data") / "profiles.json"
app = create_app(
    getenv("BANKING_SERVICE_TOKEN", "demo-server-to-bank"),
    json.loads(data_file.read_text(encoding="utf-8")),
)
