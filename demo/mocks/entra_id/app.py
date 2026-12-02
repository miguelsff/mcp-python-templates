import json
import secrets
from dataclasses import dataclass
from hmac import compare_digest
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from demo_oidc import (
    CLIENT_SECRET,
    ENTRA_ISSUER,
    FED_CALLBACK,
    FED_CLIENT,
    NO_STORE,
    TENANT,
    TENANT_URL,
    TOKEN_SECONDS,
    Fields,
    Nonempty,
    OAuthError,
    Signer,
    Tickets,
    configure_errors,
)
from fastapi import FastAPI, Form, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response


class Authorization(Fields):
    client_id: Nonempty
    redirect_uri: Nonempty
    response_type: Literal["code"]
    response_mode: Literal["query"]
    scope: Literal["openid profile"]
    state: Nonempty
    nonce: Nonempty


class Login(Fields):
    login_request: Nonempty
    action: Literal["sign_in", "cancel"]
    username: Nonempty | None = None
    password: Nonempty | None = None


class Exchange(Fields):
    grant_type: Nonempty
    client_id: Nonempty
    client_secret: Nonempty
    redirect_uri: Nonempty
    code: Nonempty


@dataclass(frozen=True)
class Grant:
    subject: str
    authorization: Authorization


def form(ticket: str, *, retry: bool = False) -> HTMLResponse:
    error = (
        "<p role='alert'>Las credenciales son incorrectas. Vuelve a intentarlo.</p>"
        if retry
        else ""
    )
    return HTMLResponse(
        f"""<!doctype html>
<html lang="es"><meta charset="utf-8"><title>Acceso a la demo</title>
<h1>Acceso a la demo bancaria</h1>{error}
<form method="post" action="/demo/login">
<input type="hidden" name="login_request" value="{ticket}">
<label>Cuenta de prueba <input name="username" autocomplete="username" required></label>
<label>Contraseña de prueba <input name="password" type="password" autocomplete="current-password" required></label>
<button name="action" value="sign_in">Ingresar</button>
</form>
<form method="post" action="/demo/login">
<input type="hidden" name="login_request" value="{ticket}">
<button name="action" value="cancel">Cancelar</button>
</form></html>""",
        status_code=401 if retry else 200,
        headers=NO_STORE,
    )


def check_tenant(tenant: str) -> None:
    if tenant != TENANT:
        raise HTTPException(404, "tenant_not_found")


def create_app() -> FastAPI:
    app = FastAPI(title="Microsoft Entra ID simulado")
    configure_errors(app)
    signer = Signer(ENTRA_ISSUER)
    requests = Tickets[Authorization]()
    codes = Tickets[Grant]()
    accounts = json.loads(
        (Path(__file__).with_name("data") / "accounts.json").read_text(encoding="utf-8")
    )

    @app.get("/health")
    @app.head("/health", include_in_schema=False)
    async def health() -> dict:
        return {"service": "entra-id", "status": "ok"}

    @app.get(
        "/{tenant}/v2.0/.well-known/openid-configuration",
        operation_id="discover_entra_oidc",
    )
    @app.head(
        "/{tenant}/v2.0/.well-known/openid-configuration", include_in_schema=False
    )
    async def discovery(tenant: str) -> Response:
        if tenant != TENANT:
            return JSONResponse({"error": "tenant_not_found"}, status_code=404)
        return JSONResponse(
            {
                "issuer": ENTRA_ISSUER,
                "authorization_endpoint": f"{TENANT_URL}/oauth2/v2.0/authorize",
                "token_endpoint": f"{TENANT_URL}/oauth2/v2.0/token",
                "jwks_uri": f"{TENANT_URL}/discovery/v2.0/keys",
                "response_types_supported": ["code"],
                "subject_types_supported": ["pairwise"],
                "id_token_signing_alg_values_supported": ["RS256"],
                "token_endpoint_auth_methods_supported": ["client_secret_post"],
            }
        )

    @app.get(
        "/{tenant}/oauth2/v2.0/authorize", operation_id="authorize_federated_client"
    )
    async def authorize(
        tenant: str, params: Annotated[Authorization, Query()]
    ) -> HTMLResponse:
        check_tenant(tenant)
        if params.client_id != FED_CLIENT or params.redirect_uri != FED_CALLBACK:
            raise OAuthError(
                "invalid_request", "Cliente o URI de retorno desconocidos."
            )
        return form(requests.issue(params))

    @app.post("/demo/login", operation_id="authenticate_demo_user")
    async def login(params: Annotated[Login, Form()]) -> Response:
        authorization = requests.get(params.login_request)
        if authorization is None:
            raise OAuthError(
                "invalid_request", "La solicitud de acceso es desconocida o ha vencido."
            )
        if params.action == "cancel":
            result = {"error": "access_denied"}
        else:
            if not params.username or not params.password:
                raise OAuthError(
                    "invalid_request", "Ingresa la cuenta y la contraseña de prueba."
                )
            account = accounts.get(params.username)
            if not account or not compare_digest(
                params.password.encode(), account["password"].encode()
            ):
                return form(params.login_request, retry=True)
            result = {"code": codes.issue(Grant(account["sub"], authorization))}
        requests.get(params.login_request, consume=True)
        query = urlencode({**result, "state": authorization.state})
        return RedirectResponse(
            f"{authorization.redirect_uri}?{query}", status_code=303, headers=NO_STORE
        )

    @app.post("/{tenant}/oauth2/v2.0/token", operation_id="exchange_entra_code")
    async def token(tenant: str, params: Annotated[Exchange, Form()]) -> JSONResponse:
        check_tenant(tenant)
        if params.grant_type != "authorization_code":
            raise OAuthError(
                "unsupported_grant_type", "Se requiere authorization_code."
            )
        if params.client_id != FED_CLIENT or not compare_digest(
            params.client_secret.encode(), CLIENT_SECRET.encode()
        ):
            raise OAuthError(
                "invalid_client", "El cliente federado no está autorizado."
            )
        grant = codes.get(params.code, consume=True)
        if grant is None or params.redirect_uri != grant.authorization.redirect_uri:
            raise OAuthError("invalid_grant", "El código federado no es válido.")
        return JSONResponse(
            {
                "id_token": signer.token(
                    FED_CLIENT,
                    grant.subject,
                    tid=TENANT,
                    nonce=grant.authorization.nonce,
                ),
                "access_token": secrets.token_urlsafe(32),
                "expires_in": TOKEN_SECONDS,
                "token_type": "Bearer",
            },
            headers=NO_STORE,
        )

    @app.get("/{tenant}/discovery/v2.0/keys", operation_id="list_entra_signing_keys")
    @app.head("/{tenant}/discovery/v2.0/keys", include_in_schema=False)
    async def jwks(tenant: str) -> dict:
        check_tenant(tenant)
        return {"keys": [signer.public]}

    return app


app = create_app()
