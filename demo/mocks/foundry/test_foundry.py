import json
from pathlib import Path

import pytest
import yaml
from app import GUIDANCE, app
from bank_chat import Conversation, decide
from fastapi.testclient import TestClient

CLIENT = TestClient(app)
URL = "/openai/v1/chat/completions"
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": name,
            "parameters": {"type": "object"},
        },
    }
    for name in [
        "list_cards",
        "list_transactions",
        "list_claims",
        "block_card",
        "create_claim",
    ]
]


def user(text):
    return {"role": "user", "content": text}


def turn(messages, tools=TOOLS):
    return CLIENT.post(
        URL, json={"model": "demo-fraud", "messages": messages, "tools": tools}
    )


def choice(messages, tools=TOOLS):
    response = turn(messages, tools)
    assert response.status_code == 200, response.text
    return response.json()["choices"][0]


def result(proposal, payload):
    return {
        "role": "tool",
        "tool_call_id": proposal["tool_calls"][0]["id"],
        "content": json.dumps(payload),
    }


@pytest.mark.parametrize(
    "phrase,topic",
    [
        ("¿Qué documentos necesito para registrar un reclamo?", "documents"),
        ("¿CUÁNTO  tiempo tengo para reclamar?", "filing"),
        ("¿Cuánto cuesta reponer la tarjeta?", "replacement"),
        ("¿Qué es phishing?", "phishing"),
        ("Necesito un canal de emergencia", "emergency"),
        ("¿Qué es un contracargo?", "chargeback"),
        ("Discrepo con el reclamo resuelto", "review"),
        ("¿Ofrecen préstamos?", "scope"),
    ],
)
def test_guidance_rules(phrase, topic):
    chat = Conversation.model_validate(
        {"model": "demo-fraud", "tools": TOOLS, "messages": [user(phrase)]}
    )
    assert decide(chat, GUIDANCE) == GUIDANCE[topic]


def test_openapi_request_examples():
    contract = Path(__file__).resolve().parents[3] / "docs/contracts/foundry.yaml"
    examples = yaml.safe_load(contract.read_text(encoding="utf-8"))["paths"][URL][
        "post"
    ]["requestBody"]["content"]["application/json"]["examples"]
    for name, example in examples.items():
        response = CLIENT.post(URL, json=example["value"])
        assert response.status_code == 200, (name, response.text)
        answer = response.json()["choices"][0]
        if name == "propuesta":
            assert (
                answer["message"]["tool_calls"][0]["function"]["name"] == "create_claim"
            )
        else:
            assert answer["finish_reason"] == "stop"
    assert (
        "10 días"
        in choice(examples["seguimientoPlazo"]["value"]["messages"])["message"][
            "content"
        ]
    )
    assert (
        "10 días"
        not in choice([user("¿Y cuánto demoran en responder?")])["message"]["content"]
    )


@pytest.mark.parametrize("start", ["Me robaron la tarjeta", "Perdí mi tarjeta"])
def test_card_selection_and_confirmation_result(start):
    history = [user(start)]
    listing = choice(history)["message"]
    assert listing["tool_calls"][0]["function"]["name"] == "list_cards"
    card = {"card_id": "card-777", "masked_number": "**** 4242", "status": "active"}
    history.extend(
        [listing, result(listing, {"status": "ok", "data": {"cards": [card]}})]
    )
    history.extend(
        [choice(history, [])["message"], user("Bloquea la que termina en 4242")]
    )
    block = choice(history)["message"]
    call = block["tool_calls"][0]["function"]
    assert call["name"] == "block_card" and json.loads(call["arguments"]) == {
        "card_id": "card-777"
    }
    for state in ["denied", "cancelled", "unknown", "error"]:
        reply = choice(
            [*history, block, result(block, {"status": state, "code": "not_found"})], []
        )
        assert (
            reply["finish_reason"] == "stop"
            and "está bloqueada" not in reply["message"]["content"]
        )
    for status, confirmed in [("active", False), ("blocked", True)]:
        reply = choice(
            [
                *history,
                block,
                result(block, {"status": "ok", "data": {**card, "status": status}}),
            ],
            [],
        )
        assert ("está bloqueada" in reply["message"]["content"]) is confirmed


def test_select_transaction_from_latest_list():
    question = user("Quiero reclamar el cargo de TIENDA RIO")
    listing = choice([question])["message"]
    assert listing["tool_calls"][0]["function"]["name"] == "list_transactions"
    row = {
        "transaction_id": "txn-888",
        "merchant": "Tienda Río",
        "date": "2026-11-25",
        "amount": "79.90",
        "currency": "PEN",
    }
    for rows, unique in [
        ([], False),
        ([row], True),
        ([row, {**row, "transaction_id": "txn-889"}], False),
    ]:
        messages = [
            question,
            listing,
            result(listing, {"status": "ok", "data": {"transactions": rows}}),
            question,
        ]
        reply = choice(messages)
        if unique:
            call = reply["message"]["tool_calls"][0]["function"]
            assert call["name"] == "create_claim" and json.loads(call["arguments"]) == {
                "transaction_id": "txn-888"
            }
        else:
            assert reply["finish_reason"] == "stop"


def test_validation_and_offered_catalog():
    messages = [user("Quiero ver mis movimientos")]
    proposal = choice(messages)["message"]
    assert proposal["tool_calls"][0]["function"]["name"] == "list_transactions"
    claims = choice([user("¿En qué estado está mi reclamo?")])["message"]
    assert claims["tool_calls"][0]["function"]["name"] == "list_claims"
    assert choice([user("No quiero bloquear mi tarjeta")])["finish_reason"] == "stop"
    assert choice(messages, [])["finish_reason"] == "stop"
    for history in [
        [*messages, proposal],
        [*messages, proposal, user("Hola")],
        [*messages, proposal, {**result(proposal, {}), "tool_call_id": "otro"}],
    ]:
        res = turn(history)
        assert (
            res.status_code == 400
            and res.json()["error"]["code"] == "invalid_tool_result"
        )
    proposal["tool_calls"][0]["function"]["arguments"] = "[]"
    assert turn([*messages, proposal]).json()["error"]["code"] == "invalid_request"
    assert (
        CLIENT.post(
            URL,
            json={
                "model": "demo-fraud",
                "messages": messages,
                "tools": [],
                "stream": True,
            },
        ).status_code
        == 400
    )
