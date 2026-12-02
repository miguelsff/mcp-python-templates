import asyncio
import json

import httpx
from app import create_app, data_file
from fastapi.testclient import TestClient


def bank():
    return create_app("service-test", json.loads(data_file.read_text(encoding="utf-8")))


HEADERS = {
    "Authorization": "Bearer service-test",
    "X-Demo-Subject": "cust-01",
    "X-Demo-Session": "session",
}


def test_queries_ownership_and_block():
    http = TestClient(bank(), headers=HEADERS)
    assert http.get("/v1/claims").json() == {"claims": []}
    assert [
        x["transaction_id"] for x in http.get("/v1/transactions").json()["transactions"]
    ] == ["txn-101", "txn-102"]
    card = http.get("/v1/cards").json()["cards"][0]
    assert card["status"] == "active"
    for _ in range(2):
        blocked = http.put("/v1/cards/card-101/block")
        assert blocked.status_code == 200 and blocked.json() == {
            **card,
            "status": "blocked",
        }
    assert http.get("/v1/cards").json()["cards"] == [blocked.json()]
    assert http.get("/v1/cards", headers={"X-Demo-Session": "otra"}).json()[
        "cards"
    ] == [card]
    assert (
        http.get("/v1/cards", headers={"X-Demo-Subject": "cust-02"}).json()["cards"]
        == []
    )
    for transaction in ("txn-202", "txn-ausente"):
        missing = http.post(
            "/v1/claims",
            headers={"Idempotency-Key": "intent"},
            json={"transaction_id": transaction},
        )
        assert missing.status_code == 404 and missing.json()["code"] == "not_found"
    assert (
        http.get(
            "/v1/cards", headers={"Authorization": "Bearer incorrecto"}
        ).status_code
        == 401
    )
    assert http.get("/v1/cards", headers={"X-Demo-Session": ""}).status_code == 400


def test_simultaneous_creation_and_lost_receipt():
    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=bank()),
            base_url="http://bank",
            headers={**HEADERS, "Idempotency-Key": "intent-101"},
        ) as http:
            body = {"transaction_id": "txn-101"}
            first, second = await asyncio.gather(
                *(http.post("/v1/claims", json=body) for _ in range(2))
            )
            assert sorted((first.status_code, second.status_code)) == [200, 201]
            retry = await http.post("/v1/claims", json=body)
            assert retry.status_code == 200
            assert (
                first.json()
                == second.json()
                == retry.json()
                == {"claim_id": "clm-101", **body, "status": "submitted"}
            )
            conflict = await http.post("/v1/claims", json={"transaction_id": "txn-102"})
            assert (
                conflict.status_code == 409
                and conflict.json()["code"] == "idempotency_conflict"
            )
            assert (await http.get("/v1/claims")).json()["claims"] == [first.json()]
            for isolation in [
                {"X-Demo-Subject": "cust-02"},
                {"X-Demo-Session": "otra"},
            ]:
                assert (await http.get("/v1/claims", headers=isolation)).json()[
                    "claims"
                ] == []

    asyncio.run(scenario())
