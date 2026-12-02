import base64
import hashlib
import json
import re
import secrets

import httpx
import jwt
import pytest

AUTH = "http://127.0.0.1:8102"
GATEWAY = "http://127.0.0.1:8100/mcp"
FOUNDRY = "http://127.0.0.1:8101/openai/v1/chat/completions"


def login(http, account):
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    callback = "http://127.0.0.1:49152/callback"
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    auth = http.get(
        AUTH + "/authorize",
        params={
            "client_id": "demo-mcp-host",
            "response_type": "code",
            "scope": "openid bank:read bank:write",
            "state": state,
            "nonce": nonce,
            "audience": GATEWAY,
            "redirect_uri": callback,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
    )
    assert auth.status_code == 302, auth.text
    form = http.get(auth.headers["location"])
    assert form.status_code == 200
    ticket = re.search(r'name="login_request" value="([^"]+)"', form.text)[1]
    result = http.post(
        form.url.join("/demo/login"),
        data={
            "login_request": ticket,
            "action": "sign_in",
            "username": f"{account}@demo.example",
            "password": f"demo-{account}",
        },
    )
    assert result.status_code == 303
    returned = http.get(result.headers["location"])
    assert returned.status_code == 302, returned.text
    uri = httpx.URL(returned.headers["location"])
    assert str(uri.copy_with(query=None)) == callback and uri.params["state"] == state
    tokens = http.post(
        AUTH + "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "demo-mcp-host",
            "redirect_uri": callback,
            "code": uri.params["code"],
            "code_verifier": verifier,
        },
    )
    tokens.raise_for_status()
    tokens = tokens.json()
    kid = jwt.get_unverified_header(tokens["id_token"])["kid"]
    key = jwt.PyJWKSet.from_dict(http.get(AUTH + "/.well-known/jwks.json").json())[kid]
    identity = jwt.decode(
        tokens["id_token"],
        key.key,
        algorithms=["RS256"],
        audience="demo-mcp-host",
        issuer=AUTH + "/",
    )
    assert identity["nonce"] == nonce
    return tokens["access_token"], identity["sub"]


def mcp(http, headers, method, params, number=1):
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if number is not None:
        body["id"] = number
    return http.post(GATEWAY, headers=headers, json=body)


def downstream_counts(logs):
    return (
        (logs / "server").read_bytes().count(b'"POST /mcp '),
        (logs / "bank").read_bytes().count(b'"POST /v1/claims '),
    )


@pytest.mark.parametrize(
    "account,subject,transaction",
    [("operativo", "cust-01", "txn-101"), ("consulta", "cust-02", "txn-202")],
)
def test_federation_and_policy(services, account, subject, transaction):
    with httpx.Client(trust_env=False) as http:
        token, actual = login(http, account)
        assert actual == subject
        headers = {
            "authorization": "Bearer " + token,
            "accept": "application/json, text/event-stream",
        }
        init = mcp(
            http,
            headers,
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "demo-test", "version": "1"},
            },
        )
        assert init.status_code == 200, init.text
        headers["mcp-protocol-version"] = init.json()["result"]["protocolVersion"]
        assert mcp(http, headers, "notifications/initialized", {}, None).is_success
        catalog = mcp(http, headers, "tools/list", {}).json()["result"]["tools"]
        assert {tool["name"] for tool in catalog} == {
            "list_cards",
            "list_transactions",
            "list_claims",
            "block_card",
            "create_claim",
        }

        def claims():
            res = mcp(
                http, headers, "tools/call", {"name": "list_claims", "arguments": {}}
            )
            return res.json()["result"]["structuredContent"]["claims"]

        assert claims() == []
        before = downstream_counts(services)
        args = {
            "name": "create_claim",
            "arguments": {"transaction_id": transaction},
            "_meta": {"demo.example/idempotency-key": "intent-101"},
        }
        write = mcp(http, headers, "tools/call", args)
        after = downstream_counts(services)
        if account == "consulta":
            assert write.status_code == 403 and write.json()["code"] == "policy_denied"
            assert after == before and claims() == []
        else:
            receipt = {
                "claim_id": "clm-101",
                "transaction_id": transaction,
                "status": "submitted",
            }
            assert write.json()["result"]["structuredContent"] == receipt
            assert after == (before[0] + 1, before[1] + 1)
            assert (
                mcp(http, headers, "tools/call", args).json()["result"][
                    "structuredContent"
                ]
                == receipt
            )
            assert claims() == [receipt]


def test_foundry_http_conversation(services):
    with httpx.Client(trust_env=False) as http:
        messages = []
        tools = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": name,
                    "parameters": {"type": "object"},
                },
            }
            for name in ("list_cards", "block_card")
        ]

        def turn(message, offered):
            messages.append(message)
            response = http.post(
                FOUNDRY,
                json={"model": "demo-fraud", "messages": messages, "tools": offered},
            )
            response.raise_for_status()
            reply = response.json()["choices"][0]["message"]
            messages.append(reply)
            return reply

        def user(text):
            return turn({"role": "user", "content": text}, tools)

        def result(call, data):
            return turn(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps({"status": "ok", "data": data}),
                },
                [],
            )

        assert "30 días" in user("¿Cuánto tiempo tengo para reclamar?")["content"]
        assert "10 días" in user("¿Y cuánto demoran en responder?")["content"]
        query = user("Me robaron la tarjeta")["tool_calls"][0]
        assert query["function"]["name"] == "list_cards"
        card = {"card_id": "card-101", "masked_number": "**** 4242", "status": "active"}
        assert "4242" in result(query, {"cards": [card]})["content"]
        selection = user("Bloquea la que termina en 4242")["tool_calls"][0]
        assert selection["function"]["name"] == "block_card"
        assert json.loads(selection["function"]["arguments"]) == {"card_id": "card-101"}
        assert (
            "bloqueada" in result(selection, {**card, "status": "blocked"})["content"]
        )
