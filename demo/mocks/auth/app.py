import base64
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from os import getenv
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from demo_oidc import (
    AUTH_URL,
    ENTRA_ISSUER,
    FED_CALLBACK,
    FED_CLIENT,
    GATEWAY,
    HOST_ID,
    NO_STORE,
    TOKEN_SECONDS,
    Fields,
    Nonempty,
    OAuthError,
    Signer,
    Tickets,
    configure_errors,
)
from fastapi import FastAPI, Form, Query
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field

if __package__:
    from .federation import Provider
else:  # uvicorn app:app --app-dir demo/mocks/auth
    from federation import Provider

DATA = Path(__file__).with_name("data")


class Authorization(Fields):
    response_type: Literal["code"]
    client_id: Nonempty
    redirect_uri: Nonempty
    audience: Nonempty
    scope: Literal["openid bank:read bank:write"]
    state: Nonempty
    nonce: Nonempty
    code_challenge: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
    code_challenge_method: Literal["S256"]


class Callback(Fields):
    state: Nonempty
    code: Nonempty | None = None
    error: Literal["access_denied"] | None = None


class Exchange(Fields):
    grant_type: Nonempty
    client_id: Nonempty
    redirect_uri: Nonempty
    code: Nonempty
    code_verifier: Annotated[str, Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")]


@dataclass(frozen=True)
class Pending:
    host: Authorization
    provider: Provider
    nonce: str


@dataclass(frozen=True)
class Grant:
    host: Authorization
    subject: str
    scope: str


def public_keys(primary: dict) -> list[dict]:
    configured = getenv("DEMO_AUTH_JWKS_FILE")
    path = Path(configured) if configured else DATA / "jwks.json"
    keys = json.loads(path.read_text(encoding="utf-8"))["keys"]
    if not isinstance(keys, list) or (configured and not keys):
        raise ValueError("Se esperaban claves públicas de prueba.")
    output = [primary]
    seen = {primary["kid"]}
    for item in keys:
        if not isinstance(item, dict) or item.get("kty") != "RSA":
            raise ValueError("Se esperaba una clave RSA.")
        key = {field: item[field] for field in ("kty", "kid", "n", "e")}
        key.update(alg=item.get("alg", "RS256"), use=item.get("use", "sig"))
        if (
            not all(isinstance(v, str) and v for v in key.values())
            or key["kid"] in seen
        ):
            raise ValueError("La clave necesita un identificador único.")
        if key["alg"] != "RS256" or key["use"] != "sig":
            raise ValueError("Se esperaba una clave de firma RS256.")
        jwt.PyJWK.from_dict(key)
        seen.add(key["kid"])
        output.append(key)
    return output


def valid_callback(uri: str) -> bool:
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/callback", uri):
        return False
    try:
        return bool(urlsplit(uri).port)
    except ValueError:
        return False


def create_app(transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    app = FastAPI(title="Auth0 simulado")
    configure_errors(app)
    signer = Signer(AUTH_URL + "/")
    requests = Tickets[Pending]()
    codes = Tickets[Grant]()
    profiles = {
        (ENTRA_ISSUER, subject): profile
        for subject, profile in json.loads(
            (DATA / "profiles.json").read_text(encoding="utf-8")
        ).items()
    }

    @app.get("/health")
    @app.head("/health", include_in_schema=False)
    async def health() -> dict:
        return {"service": "auth0", "status": "ok"}

    @app.get("/.well-known/jwks.json", operation_id="list_auth0_signing_keys")
    @app.head("/.well-known/jwks.json", include_in_schema=False)
    async def jwks() -> JSONResponse:
        try:
            keys = public_keys(signer.public)
        except (OSError, KeyError, TypeError, ValueError, jwt.PyJWTError):
            return JSONResponse({"error": "temporarily_unavailable"}, status_code=503)
        return JSONResponse({"keys": keys})

    @app.get("/authorize", operation_id="authorize_host")
    async def authorize(params: Annotated[Authorization, Query()]) -> RedirectResponse:
        if (
            params.client_id != HOST_ID
            or params.audience != GATEWAY
            or not valid_callback(params.redirect_uri)
        ):
            raise OAuthError(
                "invalid_request",
                "Revisa el cliente, la audiencia y la URI local de retorno.",
            )
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, timeout=5
        ) as http:
            provider = await Provider.discover(http)
        nonce = secrets.token_urlsafe(32)
        state = requests.issue(Pending(params, provider, nonce))
        query = urlencode(
            {
                "response_type": "code",
                "response_mode": "query",
                "scope": "openid profile",
                "client_id": FED_CLIENT,
                "redirect_uri": FED_CALLBACK,
                "state": state,
                "nonce": nonce,
            }
        )
        return RedirectResponse(
            f"{provider.authorize}?{query}", status_code=302, headers=NO_STORE
        )

    @app.get("/login/callback", operation_id="complete_federated_login")
    async def callback(params: Annotated[Callback, Query()]) -> RedirectResponse:
        if (params.code is None) == (params.error is None):
            raise OAuthError(
                "invalid_request", "Se requiere un código o la cancelación."
            )
        request = requests.get(params.state, consume=True)
        if request is None:
            raise OAuthError("invalid_request", "El estado federado no es válido.")
        if params.code is None:
            result = {"error": "access_denied"}
        else:
            async with httpx.AsyncClient(
                transport=transport, trust_env=False, timeout=5
            ) as http:
                identity = await request.provider.identity(
                    http, params.code, request.nonce
                )
            profile = profiles.get(identity)
            if profile is None:
                raise OAuthError(
                    "invalid_request", "La identidad no tiene un perfil bancario."
                )
            result = {
                "code": codes.issue(
                    Grant(request.host, profile["sub"], profile["scope"])
                )
            }
        query = urlencode({**result, "state": request.host.state})
        return RedirectResponse(
            f"{request.host.redirect_uri}?{query}", status_code=302, headers=NO_STORE
        )

    @app.post("/oauth/token", operation_id="exchange_host_code")
    async def token(params: Annotated[Exchange, Form()]) -> JSONResponse:
        if params.grant_type != "authorization_code":
            raise OAuthError(
                "unsupported_grant_type", "Se requiere authorization_code."
            )
        if params.client_id != HOST_ID:
            raise OAuthError("invalid_client", "El cliente de la demo es desconocido.")
        grant = codes.get(params.code, consume=True)
        challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(params.code_verifier.encode("ascii")).digest()
            )
            .rstrip(b"=")
            .decode("ascii")
        )
        if (
            grant is None
            or grant.host.redirect_uri != params.redirect_uri
            or not secrets.compare_digest(challenge, grant.host.code_challenge)
        ):
            raise OAuthError(
                "invalid_grant",
                "El código, la URI o el verificador PKCE son inválidos.",
            )
        return JSONResponse(
            {
                "id_token": signer.token(
                    HOST_ID, grant.subject, nonce=grant.host.nonce
                ),
                "access_token": signer.token(
                    GATEWAY,
                    grant.subject,
                    scope=grant.scope,
                    sid=secrets.token_urlsafe(32),
                ),
                "scope": grant.scope,
                "token_type": "Bearer",
                "expires_in": TOKEN_SECONDS,
            },
            headers=NO_STORE,
        )

    return app


app = create_app()
