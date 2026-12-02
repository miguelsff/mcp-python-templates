"""Recursos locales de los dos emisores de la demo."""

import secrets
import time
from os import getenv
from typing import Annotated, Generic, TypeVar

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

AUTH_URL = "http://127.0.0.1:8102"
HOST_ID = "demo-mcp-host"
GATEWAY = "http://127.0.0.1:8100/mcp"
TENANT = "11111111-1111-4111-8111-111111111111"
FED_CLIENT = "22222222-2222-4222-8222-222222222222"
FED_CALLBACK = f"{AUTH_URL}/login/callback"
TENANT_URL = (
    getenv("DEMO_ENTRA_URL", "http://127.0.0.1:8104").rstrip("/") + "/" + TENANT
)
ENTRA_ISSUER = f"{TENANT_URL}/v2.0"
CLIENT_SECRET = getenv("DEMO_ENTRA_CLIENT_SECRET", "demo-entra-client-secret")
TOKEN_SECONDS = 3600
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
Nonempty = Annotated[str, Field(min_length=1)]
T = TypeVar("T")


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OAuthError(Exception):
    def __init__(self, code: str, description: str):
        super().__init__(description)
        self.code = code


def configure_errors(app: FastAPI) -> None:
    @app.exception_handler(OAuthError)
    async def oauth_error(_: Request, exc: OAuthError) -> JSONResponse:
        return JSONResponse(
            {"error": exc.code, "error_description": str(exc)}, status_code=400
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {
                "error": "invalid_request",
                "error_description": "Revisa los campos de la solicitud.",
            },
            status_code=400,
        )


class Tickets(Generic[T]):
    """Solicitudes y códigos de un proceso. Las operaciones no ceden el control al bucle async."""

    def __init__(self, ttl: int = 300):
        self.ttl = ttl
        self._entries: dict[str, tuple[float, T]] = {}

    def issue(self, value: T) -> str:
        now = time.monotonic()
        self._entries = {
            key: entry for key, entry in self._entries.items() if entry[0] > now
        }
        key = secrets.token_urlsafe(32)
        self._entries[key] = (now + self.ttl, value)
        return key

    def get(self, key: str, *, consume: bool = False) -> T | None:
        entry = self._entries.pop(key, None) if consume else self._entries.get(key)
        if entry is None:
            return None
        expires, value = entry
        if expires <= time.monotonic():
            self._entries.pop(key, None)
            return None
        return value


class Signer:
    def __init__(self, issuer: str):
        self.issuer = issuer
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public = jwt.algorithms.RSAAlgorithm.to_jwk(
            self._key.public_key(), as_dict=True
        )
        self.public.update(kid=secrets.token_hex(12), use="sig", alg="RS256")

    def token(self, audience: str, subject: str, **claims: str) -> str:
        now = int(time.time())
        payload = {
            "iss": self.issuer,
            "aud": audience,
            "sub": subject,
            "iat": now,
            "exp": now + TOKEN_SECONDS,
            **claims,
        }
        return jwt.encode(
            payload, self._key, algorithm="RS256", headers={"kid": self.public["kid"]}
        )
