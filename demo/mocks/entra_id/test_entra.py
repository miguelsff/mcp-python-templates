import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import demo_oidc
import jwt
import pytest
from app import create_app
from demo_oidc import CLIENT_SECRET, ENTRA_ISSUER, FED_CALLBACK, FED_CLIENT, TENANT
from fastapi.testclient import TestClient

BASE = f"/{TENANT}/oauth2/v2.0"
PARAMS = {
    "response_type": "code",
    "response_mode": "query",
    "scope": "openid profile",
    "state": "state",
    "nonce": "nonce",
    "client_id": FED_CLIENT,
    "redirect_uri": FED_CALLBACK,
}


@pytest.fixture
def client():
    return TestClient(create_app(), follow_redirects=False)


def ticket(client):
    response = client.get(f"{BASE}/authorize", params=PARAMS)
    assert response.status_code == 200
    return re.search(r'name="login_request" value="([^"]+)"', response.text)[1]


def test_retry_login_and_single_use(client):
    form = {
        "login_request": ticket(client),
        "action": "sign_in",
        "username": "operativo@demo.example",
    }
    res = client.post("/demo/login", data={**form, "password": "incorrecta"})
    assert res.status_code == 401 and form["login_request"] in res.text
    res = client.post("/demo/login", data={**form, "password": "demo-operativo"})
    assert res.status_code == 303
    query = parse_qs(urlsplit(res.headers["location"]).query)
    assert query["state"] == ["state"]
    body = {
        "code": query["code"][0],
        "client_id": FED_CLIENT,
        "client_secret": CLIENT_SECRET,
        "grant_type": "authorization_code",
        "redirect_uri": FED_CALLBACK,
    }
    assert (
        client.post(
            f"{BASE}/token", data={**body, "client_secret": "incorrecta"}
        ).json()["error"]
        == "invalid_client"
    )
    tokens = client.post(f"{BASE}/token", data=body)
    assert tokens.status_code == 200 and tokens.headers["Cache-Control"] == "no-store"
    key = jwt.PyJWKSet.from_dict(
        client.get(f"/{TENANT}/discovery/v2.0/keys").json()
    ).keys[0]
    claims = jwt.decode(
        tokens.json()["id_token"],
        key.key,
        algorithms=["RS256"],
        issuer=ENTRA_ISSUER,
        audience=FED_CLIENT,
    )
    assert (claims["nonce"], claims["tid"], claims["sub"]) == (
        "nonce",
        TENANT,
        "entra-operativo",
    )
    assert client.post(f"{BASE}/token", data=body).json()["error"] == "invalid_grant"


def test_cancel_reuse_and_invalid_requests(client):
    form = {
        "login_request": ticket(client),
        "action": "cancel",
    }
    cancelled = client.post("/demo/login", data=form)
    assert cancelled.status_code == 303
    assert parse_qs(urlsplit(cancelled.headers["location"]).query) == {
        "state": ["state"],
        "error": ["access_denied"],
    }
    assert client.post("/demo/login", data=form).status_code == 400
    assert (
        client.get(
            f"{BASE}/authorize",
            params={**PARAMS, "redirect_uri": "http://127.0.0.1:9999/callback"},
        ).status_code
        == 400
    )
    assert client.get("/otro/v2.0/.well-known/openid-configuration").status_code == 404


def test_request_expiry(client, monkeypatch):
    clock = SimpleNamespace(monotonic=lambda: 100)
    monkeypatch.setattr(demo_oidc, "time", clock)
    identifier = ticket(client)
    clock.monotonic = lambda: 401
    assert (
        client.post(
            "/demo/login", data={"login_request": identifier, "action": "cancel"}
        ).status_code
        == 400
    )
