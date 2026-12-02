from os import getenv

from fastapi import FastAPI
from fastapi.responses import JSONResponse

ENTRA_URL = getenv("DEMO_ENTRA_URL", "http://127.0.0.1:8104")
ENTRA_TENANT = "11111111-1111-4111-8111-111111111111"
app = FastAPI(title="Microsoft Entra ID simulado")


@app.get("/health")
@app.head("/health", include_in_schema=False)
async def health() -> JSONResponse:
    return JSONResponse({"service": "entra-id", "status": "ok"})


@app.get("/{tenant}/v2.0/.well-known/openid-configuration")
@app.head("/{tenant}/v2.0/.well-known/openid-configuration", include_in_schema=False)
async def discovery(tenant: str) -> JSONResponse:
    if tenant != ENTRA_TENANT:
        return JSONResponse({"error": "tenant_not_found"}, status_code=404)
    tenant_url = f"{ENTRA_URL}/{ENTRA_TENANT}"
    return JSONResponse(
        {
            "issuer": f"{tenant_url}/v2.0",
            "authorization_endpoint": f"{tenant_url}/oauth2/v2.0/authorize",
            "token_endpoint": f"{tenant_url}/oauth2/v2.0/token",
            "jwks_uri": f"{tenant_url}/discovery/v2.0/keys",
            "response_types_supported": ["code"],
            "subject_types_supported": ["pairwise"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "token_endpoint_auth_methods_supported": ["client_secret_post"],
        }
    )


@app.post("/demo/login", status_code=501)
async def federated_login() -> JSONResponse:
    return JSONResponse({"error": "not_implemented"}, status_code=501)


@app.get("/{tenant}/oauth2/v2.0/authorize", status_code=501)
@app.head("/{tenant}/oauth2/v2.0/authorize", include_in_schema=False)
@app.post("/{tenant}/oauth2/v2.0/token", status_code=501)
@app.get("/{tenant}/discovery/v2.0/keys", status_code=501)
@app.head("/{tenant}/discovery/v2.0/keys", include_in_schema=False)
async def tenant_login(tenant: str) -> JSONResponse:
    return await federated_login()
