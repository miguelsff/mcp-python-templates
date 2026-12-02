import base64
import hashlib
import json
import time
from types import SimpleNamespace

import demo_oidc
import httpx
import jwt
import pytest
from app import create_app
from demo_oidc import (
    AUTH_URL,
    ENTRA_ISSUER,
    FED_CLIENT,
    GATEWAY,
    HOST_ID,
    TENANT,
    TENANT_URL,
    Signer,
)
from fastapi.testclient import TestClient

VERIFIER = "a" * 43
PARAMS = {
    "client_id": HOST_ID,
    "audience": GATEWAY,
    "response_type": "code",
    "scope": "openid bank:read bank:write",
    "redirect_uri": "http://127.0.0.1:49152/callback",
    "nonce": "host-nonce",
    "state": "host-state",
    "code_challenge_method": "S256",
    "code_challenge": base64.urlsafe_b64encode(
        hashlib.sha256(VERIFIER.encode()).digest()
    )
    .decode()
    .rstrip("="),
}


def query(res):
    assert res.status_code == 302, res.text
    return dict(httpx.URL(res.headers["location"]).params)


@pytest.fixture
def federation(monkeypatch):
    monkeypatch.delenv("DEMO_AUTH_JWKS_FILE", raising=False)
    signer = Signer(ENTRA_ISSUER)
    settings = {}

    def entra(req):
        url = str(req.url)
        if url.endswith("openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": ENTRA_ISSUER,
                    "authorization_endpoint": TENANT_URL + "/authorize",
                    "token_endpoint": TENANT_URL + "/token",
                    "jwks_uri": TENANT_URL + "/keys",
                },
            )
        if url.endswith("/keys"):
            return httpx.Response(200, json={"keys": [signer.public]})
        assert req.method == "POST" and url.endswith("/token")
        signer.issuer = settings.get("iss", ENTRA_ISSUER)
        token = settings.get("signer", signer).token(
            settings.get("aud", FED_CLIENT),
            settings.get("sub", "entra-consulta"),
            tid=settings.get("tid", TENANT),
            nonce=settings["nonce"],
        )
        return httpx.Response(200, json={"id_token": token})

    http = TestClient(create_app(httpx.MockTransport(entra)), follow_redirects=False)
    fed = query(http.get("/authorize", params=PARAMS))
    assert fed["state"] != PARAMS["state"] and fed["nonce"] != PARAMS["nonce"]
    settings["nonce"] = fed["nonce"]
    return http, fed["state"], settings


def exchange(http, state):
    return query(
        http.get("/login/callback", params={"code": "federado", "state": state})
    )


def token_form(code):
    return {
        "code": code,
        "client_id": HOST_ID,
        "grant_type": "authorization_code",
        "redirect_uri": PARAMS["redirect_uri"],
        "code_verifier": VERIFIER,
    }


def test_token_audiences_scope_nonce_and_reuse(federation):
    http, state, _ = federation
    redirect = exchange(http, state)
    assert redirect["state"] == PARAMS["state"]
    form = token_form(redirect["code"])
    tokens = http.post("/oauth/token", data=form)
    assert tokens.status_code == 200 and tokens.headers["pragma"] == "no-cache"
    key = jwt.PyJWKSet.from_dict(http.get("/.well-known/jwks.json").json()).keys[0]
    for field, aud in [("id_token", HOST_ID), ("access_token", GATEWAY)]:
        claims = jwt.decode(
            tokens.json()[field],
            key.key,
            algorithms=["RS256"],
            issuer=AUTH_URL + "/",
            audience=aud,
        )
        assert claims["sub"] == "cust-02"
        if field == "id_token":
            assert claims["nonce"] == PARAMS["nonce"]
        else:
            assert claims["scope"] == "openid bank:read" and claims["sid"]
    assert http.post("/oauth/token", data=form).json()["error"] == "invalid_grant"


@pytest.mark.parametrize(
    "change",
    [
        {"nonce": "otro"},
        {"tid": "otro"},
        {"iss": "otro"},
        {"aud": "otro"},
        {"sub": "desconocido"},
        {"signer": None},
    ],
)
def test_federated_token_validation(federation, change):
    http, state, settings = federation
    settings.update(change if "signer" not in change else {"signer": Signer("otro")})
    response = http.get("/login/callback", params={"code": "federado", "state": state})
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


@pytest.mark.parametrize(
    "change",
    [{"code_verifier": "b" * 43}, {"redirect_uri": "http://127.0.0.1:49200/callback"}],
)
def test_bound_host_code(federation, change):
    http, state, _ = federation
    form = token_form(exchange(http, state)["code"])
    assert (
        http.post("/oauth/token", data={**form, **change}).json()["error"]
        == "invalid_grant"
    )


def test_cancel_and_unrecognized_state(federation):
    http, state, _ = federation
    assert (
        http.get(
            "/login/callback", params={"state": "otro", "error": "access_denied"}
        ).status_code
        == 400
    )
    cancelled = query(
        http.get("/login/callback", params={"state": state, "error": "access_denied"})
    )
    assert cancelled == {"state": PARAMS["state"], "error": "access_denied"}
    assert (
        http.get(
            "/login/callback", params={"state": state, "code": "usado"}
        ).status_code
        == 400
    )
    assert (
        http.get(
            "/authorize", params={**PARAMS, "redirect_uri": "http://127.0.0.1:8100/mcp"}
        ).status_code
        == 400
    )


def test_expired_host_code(federation, monkeypatch):
    http, state, _ = federation
    form = token_form(exchange(http, state)["code"])
    later = time.monotonic() + 301
    monkeypatch.setattr(demo_oidc, "time", SimpleNamespace(monotonic=lambda: later))
    response = http.post("/oauth/token", data=form)
    assert response.status_code == 400 and response.json()["error"] == "invalid_grant"


def test_expired_federated_identity(federation, monkeypatch):
    http, state, _ = federation
    earlier = time.time() - 3601
    clock = SimpleNamespace(monotonic=time.monotonic, time=lambda: earlier)
    monkeypatch.setattr(demo_oidc, "time", clock)
    response = http.get("/login/callback", params={"code": "federado", "state": state})
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


def test_extra_public_jwks_file(federation, tmp_path, monkeypatch):
    http, _, _ = federation
    extra = Signer("test").public
    source = tmp_path / "public.json"
    source.write_text(
        json.dumps({"keys": [{**extra, "irrelevant": "omit"}]}), encoding="utf-8"
    )
    monkeypatch.setenv("DEMO_AUTH_JWKS_FILE", str(source))
    keys = http.get("/.well-known/jwks.json").json()["keys"]
    fields = {"kty", "kid", "n", "e", "alg", "use"}
    assert len(keys) == 2 and keys[0]["kid"] != extra["kid"]
    assert keys[1] == {field: extra[field] for field in fields}
    source.write_text("{}", encoding="utf-8")
    assert http.get("/.well-known/jwks.json").status_code == 503
