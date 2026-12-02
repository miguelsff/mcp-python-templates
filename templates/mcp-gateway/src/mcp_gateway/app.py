from dataclasses import dataclass
from os import getenv

import httpx
import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

MCP_METHODS = frozenset(
    {"initialize", "notifications/initialized", "ping", "tools/list", "tools/call"}
)
TRANSPORT_HEADERS = ("accept", "content-type", "mcp-protocol-version", "mcp-session-id")


@dataclass(frozen=True)
class GatewaySettings:
    issuer: str
    audience: str
    jwks_url: str
    policy_url: str
    server_url: str
    service_token: str

    @classmethod
    def from_environment(cls) -> "GatewaySettings":
        return cls(
            issuer=getenv("MCP_GATEWAY_ISSUER", ""),
            audience=getenv("MCP_GATEWAY_AUDIENCE", ""),
            jwks_url=getenv("MCP_GATEWAY_JWKS_URL", ""),
            policy_url=getenv("MCP_GATEWAY_POLICY_URL", ""),
            server_url=getenv("MCP_SERVER_URL", ""),
            service_token=getenv("MCP_GATEWAY_SERVICE_TOKEN", ""),
        )


@dataclass(frozen=True)
class Identity:
    subject: str
    session: str
    scope: str


class GatewayError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def is_header_value(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and all("!" <= char <= "~" for char in value)
    )


async def authenticate(
    request: Request, http: httpx.AsyncClient, settings: GatewaySettings
) -> Identity:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise GatewayError(401, "invalid_token")
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
            raise jwt.InvalidTokenError("Se requiere una clave RS256 identificada.")
    except jwt.InvalidTokenError as error:
        raise GatewayError(401, "invalid_token") from error

    if not settings.jwks_url or not settings.issuer or not settings.audience:
        raise GatewayError(503, "authorization_unavailable")
    try:
        response = await http.get(settings.jwks_url)
        response.raise_for_status()
        keys = jwt.PyJWKSet.from_dict(response.json()).keys
    except (httpx.HTTPError, ValueError, TypeError, jwt.PyJWTError) as error:
        raise GatewayError(503, "authorization_unavailable") from error

    signing_keys = [
        key
        for key in keys
        if key.key_id == kid
        and key.algorithm_name == "RS256"
        and key.public_key_use in (None, "sig")
    ]
    if len(signing_keys) != 1:
        raise GatewayError(401, "invalid_token")
    try:
        claims = jwt.decode(
            token,
            signing_keys[0].key,
            algorithms=["RS256"],
            issuer=settings.issuer,
            audience=settings.audience,
            options={
                "require": ["exp", "iss", "aud", "sub", "sid", "scope"],
                "strict_aud": True,
            },
        )
    except jwt.InvalidTokenError as error:
        raise GatewayError(401, "invalid_token") from error
    subject, session, scope = claims["sub"], claims["sid"], claims["scope"]
    if (
        not is_header_value(subject)
        or not is_header_value(session)
        or not isinstance(scope, str)
    ):
        raise GatewayError(401, "invalid_token")
    return Identity(subject, session, scope)


async def authorize(
    http: httpx.AsyncClient, policy_url: str, identity: Identity, params: object
) -> None:
    if (
        not isinstance(params, dict)
        or not isinstance(params.get("name"), str)
        or not params["name"]
    ):
        raise GatewayError(400, "invalid_request")
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        raise GatewayError(400, "invalid_request")
    target = {
        "sub": identity.subject,
        "scope": identity.scope,
        "tool": params["name"],
        "resource": arguments.get("card_id", arguments.get("transaction_id")),
    }
    if not policy_url:
        raise GatewayError(503, "authorization_unavailable")
    try:
        response = await http.post(policy_url, json={"input": target})
        response.raise_for_status()
        document = response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise GatewayError(503, "authorization_unavailable") from error
    decision = document.get("result") if isinstance(document, dict) else None
    if decision is False:
        raise GatewayError(403, "policy_denied")
    if decision is not True:
        raise GatewayError(503, "authorization_unavailable")


async def health(_: Request) -> JSONResponse:
    return JSONResponse({"service": "mcp-gateway", "status": "ok"})


def create_app(settings: GatewaySettings) -> FastAPI:
    async def proxy(request: Request) -> Response:
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                identity = await authenticate(request, http, settings)
                message = None
                if request.method == "POST":
                    try:
                        message = await request.json()
                    except ValueError as error:
                        raise GatewayError(400, "invalid_request") from error
                    method = (
                        message.get("method") if isinstance(message, dict) else None
                    )
                    if not isinstance(method, str) or method not in MCP_METHODS:
                        raise GatewayError(400, "invalid_request")
                    if method == "tools/call":
                        await authorize(
                            http, settings.policy_url, identity, message.get("params")
                        )
                if not settings.server_url or not settings.service_token:
                    raise GatewayError(503, "upstream_unavailable")
                headers = {
                    name: request.headers[name]
                    for name in TRANSPORT_HEADERS
                    if name in request.headers
                }
                headers.update(
                    {
                        "Authorization": f"Bearer {settings.service_token}",
                        "X-Demo-Subject": identity.subject,
                        "X-Demo-Session": identity.session,
                    }
                )
                if request.method == "POST":
                    headers["content-type"] = "application/json"
                upstream = await http.request(
                    request.method, settings.server_url, headers=headers, json=message
                )
                response_headers = {
                    name: upstream.headers[name]
                    for name in TRANSPORT_HEADERS
                    if name in upstream.headers
                }
                return Response(
                    upstream.content,
                    status_code=upstream.status_code,
                    headers=response_headers,
                )
        except GatewayError as error:
            headers = (
                {"WWW-Authenticate": 'Bearer error="invalid_token"'}
                if error.status == 401
                else None
            )
            return JSONResponse(
                {"code": error.code}, status_code=error.status, headers=headers
            )
        except httpx.RequestError:
            return JSONResponse({"code": "upstream_unavailable"}, status_code=503)

    app = FastAPI(title="MCP Gateway", openapi_url=None)
    app.add_api_route("/health", health, methods=["GET", "HEAD"])
    app.add_api_route("/mcp", proxy, methods=["POST", "GET", "HEAD", "DELETE"])
    return app


app = create_app(GatewaySettings.from_environment())
