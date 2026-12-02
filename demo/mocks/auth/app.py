import json
from os import getenv
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

PUBLIC_FIELDS = frozenset({"kty", "kid", "n", "e", "alg", "use"})
DEFAULT_JWKS = Path(__file__).with_name("data") / "jwks.json"
app = FastAPI(title="Auth0 simulado")


@app.get("/health")
@app.head("/health", include_in_schema=False)
async def health() -> JSONResponse:
    return JSONResponse({"service": "auth0", "status": "ok"})


@app.get("/.well-known/jwks.json")
@app.head("/.well-known/jwks.json", include_in_schema=False)
def jwks() -> JSONResponse:
    path = Path(getenv("DEMO_AUTH_JWKS_FILE", str(DEFAULT_JWKS)))
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        keys = document.get("keys") if isinstance(document, dict) else None
    except (OSError, ValueError):
        keys = None
    if (
        not isinstance(keys, list)
        or not keys
        or any(
            not isinstance(key, dict) or not {"kid", "kty", "n", "e"} <= key.keys()
            for key in keys
        )
    ):
        return JSONResponse({"error": "temporarily_unavailable"}, status_code=503)
    return JSONResponse(
        {
            "keys": [
                {name: value for name, value in key.items() if name in PUBLIC_FIELDS}
                for key in keys
            ]
        }
    )


@app.get("/authorize", status_code=501)
@app.head("/authorize", include_in_schema=False)
@app.get("/login/callback", status_code=501)
@app.head("/login/callback", include_in_schema=False)
@app.post("/oauth/token", status_code=501)
async def federated_login() -> JSONResponse:
    return JSONResponse({"error": "not_implemented"}, status_code=501)
