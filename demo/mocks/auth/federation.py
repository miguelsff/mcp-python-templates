from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import jwt
from demo_oidc import (
    CLIENT_SECRET,
    ENTRA_ISSUER,
    FED_CALLBACK,
    FED_CLIENT,
    TENANT,
    TENANT_URL,
    OAuthError,
)


async def document(
    http: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    data: dict[str, str] | None = None,
) -> dict:
    try:
        response = await http.request(method, url, data=data)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OAuthError(
            "invalid_request", "No se pudo completar el acceso con Entra ID."
        ) from exc
    if not isinstance(payload, dict):
        raise OAuthError("invalid_request", "La respuesta de Entra ID es inválida.")
    return payload


@dataclass(frozen=True)
class Provider:
    authorize: str
    token: str
    jwks: str

    @classmethod
    async def discover(cls, http: httpx.AsyncClient) -> "Provider":
        metadata = await document(
            http, "GET", f"{ENTRA_ISSUER}/.well-known/openid-configuration"
        )
        if metadata.get("issuer") != ENTRA_ISSUER:
            raise OAuthError(
                "invalid_request", "El emisor descubierto no corresponde al tenant."
            )
        endpoints = []
        for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            url = metadata.get(field)
            if (
                not isinstance(url, str)
                or not url.startswith(TENANT_URL + "/")
                or urlsplit(url).fragment
            ):
                raise OAuthError(
                    "invalid_request",
                    "Falta un endpoint local del tenant en el descubrimiento.",
                )
            endpoints.append(url)
        return cls(*endpoints)

    async def identity(
        self, http: httpx.AsyncClient, code: str, nonce: str
    ) -> tuple[str, str]:
        response = await document(
            http,
            "POST",
            self.token,
            data={
                "grant_type": "authorization_code",
                "client_id": FED_CLIENT,
                "client_secret": CLIENT_SECRET,
                "redirect_uri": FED_CALLBACK,
                "code": code,
            },
        )
        keys = await document(http, "GET", self.jwks)
        try:
            token = response["id_token"]
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not header.get("kid"):
                raise ValueError("Cabecera de firma inválida.")
            candidates = [
                key
                for key in jwt.PyJWKSet.from_dict(keys).keys
                if key.key_id == header["kid"]
                and key.algorithm_name == "RS256"
                and key.public_key_use == "sig"
            ]
            if len(candidates) != 1:
                raise ValueError("Se esperaba una clave de firma del tenant.")
            claims = jwt.decode(
                token,
                candidates[0].key,
                algorithms=["RS256"],
                issuer=ENTRA_ISSUER,
                audience=FED_CLIENT,
                options={
                    "require": ["iss", "sub", "aud", "exp", "iat", "tid", "nonce"],
                    "strict_aud": True,
                },
            )
            if (
                claims["tid"] != TENANT
                or claims["nonce"] != nonce
                or not isinstance(claims["sub"], str)
            ):
                raise ValueError("La identidad no corresponde a esta solicitud.")
        except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
            raise OAuthError(
                "invalid_request", "El token de identidad federado es inválido."
            ) from exc
        return claims["iss"], claims["sub"]
