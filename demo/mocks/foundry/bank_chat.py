import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Name = Literal[
    "list_cards", "list_transactions", "list_claims", "block_card", "create_claim"
]
Text = Annotated[str, Field(min_length=1)]


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TextMessage(ClosedModel):
    role: Literal["system", "user", "assistant"]
    content: Text


class FunctionCall(BaseModel):
    name: Name
    arguments: Text


class Call(BaseModel):
    id: Text
    type: Literal["function"]
    function: FunctionCall


class AssistantCall(ClosedModel):
    role: Literal["assistant"]
    content: None = None
    tool_calls: Annotated[list[Call], Field(min_length=1, max_length=1)]


class ToolResult(ClosedModel):
    role: Literal["tool"]
    tool_call_id: Text
    content: Text


class Parameters(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: Literal["object"]


class FunctionDefinition(BaseModel):
    name: Name
    description: Text
    parameters: Parameters


class Tool(BaseModel):
    type: Literal["function"]
    function: FunctionDefinition


class Conversation(ClosedModel):
    model: Literal["demo-fraud"]
    messages: Annotated[
        list[TextMessage | AssistantCall | ToolResult], Field(min_length=1)
    ]
    tools: list[Tool]
    stream: Literal[False] = False


class ChatError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def json_object(value: str, code: str) -> dict:
    try:
        result = json.loads(value)
    except ValueError as exc:
        raise ChatError(code, "Se esperaba un objeto JSON.") from exc
    if not isinstance(result, dict):
        raise ChatError(code, "Se esperaba un objeto JSON.")
    return result


def normalize(value: str) -> str:
    letters = unicodedata.normalize("NFD", value.casefold())
    return " ".join("".join(c for c in letters if not unicodedata.combining(c)).split())


LIST_FIELDS = {
    "list_cards": ("cards", ("card_id", "masked_number", "status")),
    "list_transactions": (
        "transactions",
        ("transaction_id", "merchant", "date", "amount", "currency"),
    ),
    "list_claims": ("claims", ("claim_id", "transaction_id", "status")),
}


@dataclass
class History:
    lists: dict[str, list[dict]] = field(default_factory=dict)
    questions: list[str] = field(default_factory=list)
    last_reply: str = ""


def describe_result(call: Call, payload: dict, history: History) -> str:
    status = payload.get("status")
    if status == "denied":
        return "La entidad denegó la operación. La acción no se ejecutó."
    if status == "cancelled":
        return "Cancelaste la operación."
    if status == "unknown":
        return "El resultado está pendiente de confirmación."
    if status == "error":
        return {
            "not_found": "El recurso seleccionado no está disponible.",
            "invalid_token": "Tu sesión ya no es válida. Inicia sesión de nuevo.",
            "authorization_unavailable": "La autorización está temporalmente indisponible.",
        }.get(
            payload.get("code") if isinstance(payload.get("code"), str) else "",
            "La operación devolvió un error.",
        )
    data = payload.get("data")
    if status != "ok" or not isinstance(data, dict):
        raise ChatError(
            "invalid_tool_result",
            "El resultado debe indicar su estado y los datos correspondientes.",
        )
    name = call.function.name
    if name in LIST_FIELDS:
        key, fields = LIST_FIELDS[name]
        rows = data.get(key)
        if not isinstance(rows, list) or not all(
            isinstance(row, dict)
            and all(isinstance(row.get(k), str) and row[k] for k in fields)
            for row in rows
        ):
            raise ChatError("invalid_tool_result", "La lista recibida está incompleta.")
        history.lists[name] = rows
        if not rows:
            return "La consulta no devolvió registros."
        return "\n".join(" · ".join(row[k] for k in fields) for row in rows)
    args = json_object(call.function.arguments, "invalid_request")
    if name == "block_card":
        if (
            data.get("status") == "blocked"
            and data.get("card_id") == args.get("card_id")
            and data.get("card_id")
        ):
            return f"Tu tarjeta {data.get('masked_number') or data['card_id']} está bloqueada."
        return (
            "El resultado recibido no confirma el bloqueo de la tarjeta seleccionada."
        )
    if (
        data.get("status") == "submitted"
        and data.get("claim_id")
        and data.get("transaction_id")
        and data["transaction_id"] == args.get("transaction_id")
    ):
        return f"Tu reclamo se registró con la referencia {data['claim_id']}."
    return "El resultado recibido no confirma el registro del reclamo seleccionado."


def read_history(chat: Conversation) -> History:
    history = History()
    pending = None
    for message in chat.messages:
        if isinstance(message, ToolResult):
            if pending is None or message.tool_call_id != pending.id:
                raise ChatError(
                    "invalid_tool_result",
                    "El resultado no corresponde a una propuesta pendiente.",
                )
            history.last_reply = describe_result(
                pending, json_object(message.content, "invalid_tool_result"), history
            )
            pending = None
        elif pending is not None:
            raise ChatError(
                "invalid_tool_result", "Falta el resultado de la propuesta anterior."
            )
        elif isinstance(message, AssistantCall):
            pending = message.tool_calls[0]
            json_object(pending.function.arguments, "invalid_request")
        elif message.role == "user":
            history.questions.append(normalize(message.content))
    if pending is not None:
        raise ChatError(
            "invalid_tool_result", "Falta el resultado de la propuesta pendiente."
        )
    return history


@dataclass(frozen=True)
class Proposal:
    name: Name
    arguments: dict[str, str] = field(default_factory=dict)


def select_resource(question: str, history: History, *, card: bool) -> str | Proposal:
    listing = "list_cards" if card else "list_transactions"
    operation = "block_card" if card else "create_claim"
    field_name = "card_id" if card else "transaction_id"
    explicit = re.findall(r"\bcard-[\w-]+\b" if card else r"\btxn-[\w-]+\b", question)
    rows = history.lists.get(listing)
    if rows is None:
        if len(explicit) == 1:
            return Proposal(operation, {field_name: explicit[0]})
        return Proposal(listing)
    if explicit:
        matches = [row for row in rows if normalize(row[field_name]) in explicit]
    elif card:
        endings = re.findall(r"\b[0-9]{4}\b", question)
        matches = [row for row in rows if row["masked_number"][-4:] in endings]
    else:
        amounts = re.findall(r"\b\d+[.,]\d{2}\b", question)
        merchants = [row for row in rows if normalize(row["merchant"]) in question]
        matches = merchants
        if amounts:
            values = {v.replace(",", ".") for v in amounts}
            matches = [row for row in merchants if row["amount"] in values]
    if len(matches) == 1:
        return Proposal(operation, {field_name: matches[0][field_name]})
    return "Indica la referencia exacta de un recurso de la última lista."


TOPICS = (
    ("documents", ("document", "comprobante", "requisito")),
    ("replacement", ("reposicion", "reponer", "reemplaz")),
    ("review", ("discrep", "no estoy de acuerdo", "reclamo resuelto", "apelar")),
    ("phishing", ("phishing", "enlace sospechoso", "mensaje sospechoso")),
    ("emergency", ("emergencia", "a donde llam", "donde report")),
    ("chargeback", ("contracargo",)),
)

CLAIM_ACTIONS = (
    "reclamar",
    "registrar reclamo",
    "registrar un reclamo",
    "presentar un reclamo",
    "presentar reclamo",
)


def decide(chat: Conversation, guidance: dict[str, str]) -> str | Proposal:
    history = read_history(chat)
    last = chat.messages[-1]
    if isinstance(last, ToolResult):
        return history.last_reply
    if not isinstance(last, TextMessage) or last.role != "user":
        raise ChatError(
            "invalid_request",
            "Se requiere una pregunta o el resultado de una herramienta.",
        )
    question = history.questions[-1]
    previous = history.questions[-2] if len(history.questions) > 1 else ""
    if any(word in question for word in ("prestamo", "tipo de cambio")):
        return guidance["scope"]
    for topic, words in TOPICS:
        if any(word in question for word in words):
            return guidance[topic]
    claim_context = "reclam" in question or "reclam" in previous
    if claim_context and any(
        word in question for word in ("responder", "respuesta", "contest", "resuelv")
    ):
        return guidance["response"]
    if claim_context and any(
        word in question
        for word in ("plazo", "cuanto tiempo", "cuantos dias", "hasta cuando")
    ):
        return guidance["filing"]
    decision: str | Proposal
    if re.search(
        r"\bno (?:quiero |deseo |vayas a )?(?:bloqu|reclam|registr|present)", question
    ):
        return "Puedes seguir consultando tus tarjetas, movimientos y reclamos."
    if "bloque" in question or (
        re.fullmatch(
            r"(?:la (?:que termina en |terminada en )?)?(?:card-[\w-]+|\d{4})[.!]?",
            question,
        )
        and any(word in previous for word in ("bloque", "robaron", "robo", "perdi"))
    ):
        decision = select_resource(question, history, card=True)
    elif any(
        word in question
        for word in ("robaron", "robo", "perdi", "mis tarjetas", "listar tarjetas")
    ):
        decision = Proposal("list_cards")
    elif any(word in question for word in CLAIM_ACTIONS) or (
        re.fullmatch(r"(?:el (?:cargo )?)?txn-[\w-]+[.!]?", question)
        and any(word in previous for word in CLAIM_ACTIONS)
    ):
        decision = select_resource(question, history, card=False)
    elif (
        "movimiento" in question
        or "transacciones" in question
        or "mis cargos" in question
    ):
        decision = Proposal("list_transactions")
    elif "reclamo" in question and any(
        word in question for word in ("estado", "mis reclamos", "consulta", "listar")
    ):
        decision = Proposal("list_claims")
    else:
        return guidance["scope"]
    if isinstance(decision, Proposal) and decision.name not in {
        tool.function.name for tool in chat.tools
    }:
        return "La herramienta necesaria para esta consulta no está disponible en este turno."
    return decision
