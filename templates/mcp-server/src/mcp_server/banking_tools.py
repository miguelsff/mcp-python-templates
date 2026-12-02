from dataclasses import dataclass
from functools import partial
from urllib.parse import quote

import httpx
from mcp.types import Tool

from mcp_server.tools import ToolBinding, ToolContext, ToolExecutionError

IDEMPOTENCY_KEY = "demo.example/idempotency-key"


@dataclass(frozen=True)
class BankingOperation:
    name: str
    description: str
    method: str
    path: str
    parameter: str | None = None

    def definition(self) -> Tool:
        properties = (
            {self.parameter: {"type": "string", "minLength": 1}}
            if self.parameter
            else {}
        )
        return Tool(
            name=self.name,
            description=self.description,
            inputSchema={
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        )


OPERATIONS = (
    BankingOperation(
        "list_cards", "Lista las tarjetas del titular.", "GET", "/v1/cards"
    ),
    BankingOperation(
        "list_transactions",
        "Lista los movimientos del titular.",
        "GET",
        "/v1/transactions",
    ),
    BankingOperation(
        "list_claims", "Lista los reclamos del titular.", "GET", "/v1/claims"
    ),
    BankingOperation(
        "block_card",
        "Bloquea una tarjeta del titular.",
        "PUT",
        "/v1/cards/{card_id}/block",
        "card_id",
    ),
    BankingOperation(
        "create_claim",
        "Presenta un reclamo sobre un cargo propio.",
        "POST",
        "/v1/claims",
        "transaction_id",
    ),
)


@dataclass(frozen=True)
class BankingAPI:
    url: str
    token: str

    async def execute(
        self,
        operation: BankingOperation,
        context: ToolContext,
        arguments: dict[str, object],
    ) -> dict[str, object]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "X-Demo-Subject": context.subject,
            "X-Demo-Session": context.session,
        }
        path = operation.path
        body = None
        if operation.name == "block_card":
            path = path.format(card_id=quote(str(arguments["card_id"]), safe=""))
        if operation.name == "create_claim":
            key = context.metadata.get(IDEMPOTENCY_KEY)
            if (
                not isinstance(key, str)
                or not key
                or any(not "!" <= char <= "~" for char in key)
            ):
                raise ToolExecutionError(
                    "invalid_request", "Se requiere una clave de idempotencia válida."
                )
            headers["Idempotency-Key"] = key
            body = {"transaction_id": arguments["transaction_id"]}
        try:
            async with httpx.AsyncClient(
                base_url=self.url, timeout=10, trust_env=False
            ) as http:
                response = await http.request(
                    operation.method, path, headers=headers, json=body
                )
            result = response.json()
        except (httpx.RequestError, ValueError) as error:
            code = (
                "banking_unavailable"
                if operation.method == "GET"
                else "outcome_unknown"
            )
            raise ToolExecutionError(
                code, "No se recibió una respuesta válida de Banca."
            ) from error
        if not isinstance(result, dict):
            raise ToolExecutionError(
                "banking_unavailable", "Banca devolvió una respuesta inválida."
            )
        if not response.is_success:
            code = result.get("code", "banking_unavailable")
            message = result.get("message", "Banca no pudo completar la operación.")
            raise ToolExecutionError(str(code), str(message))
        return result


def banking_tools(url: str, token: str) -> list[ToolBinding]:
    banking_api = BankingAPI(url, token)
    return [
        ToolBinding(operation.definition(), partial(banking_api.execute, operation))
        for operation in OPERATIONS
    ]
