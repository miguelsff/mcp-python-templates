# Plantilla MCP Gateway

El Gateway usa FastAPI para exponer `/mcp`. Verifica el token RS256 con las claves públicas del emisor. Antes de reenviar `tools/call`, requiere una decisión explícita de OPA.

## Arranque

Desde esta carpeta, ejecuta `uv run uvicorn mcp_gateway.app:app --port 8100`. `uv` instala las dependencias en el entorno de esta plantilla.

Comprueba el arranque en `http://127.0.0.1:8100/health`. Para habilitar `/mcp`, configura `MCP_GATEWAY_ISSUER`, `MCP_GATEWAY_AUDIENCE`, `MCP_GATEWAY_JWKS_URL`, `MCP_GATEWAY_POLICY_URL`, `MCP_SERVER_URL` y `MCP_GATEWAY_SERVICE_TOKEN`.
