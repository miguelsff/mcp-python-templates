# Demo local de atención de fraude con tarjetas

El MCP Server ejecuta las cinco herramientas de `banking_tools.py` y llama a `api-banking` mediante HTTP. Por ejemplo, `list_cards` ejecuta `GET /v1/cards`. El Gateway consulta a OPA antes de reenviar cada llamada a una herramienta. La API bancaria aplica las reglas de titularidad y conserva el estado en memoria por titular y sesión.

## Arranque

Instala [OPA](https://www.openpolicyagent.org/docs) para usar la política de ejemplo. Ejecuta cada comando desde la raíz del repositorio en su propia terminal. `uv` resuelve las dependencias de cada servicio en el entorno que corresponde a su `pyproject.toml`.

| Componente | Comando |
| --- | --- |
| OPA | `opa run --server --addr 127.0.0.1:8181 demo/policies/authz.rego` |
| MCP Gateway | `uv run --project templates/mcp-gateway --env-file demo/.env.example uvicorn mcp_gateway.app:app --port 8100` |
| Foundry | `uv run --project demo/mocks/foundry uvicorn app:app --app-dir demo/mocks/foundry --port 8101` |
| Auth0 | `uv run --project demo/mocks/auth uvicorn app:app --app-dir demo/mocks/auth --port 8102` |
| API bancaria | `uv run --project demo/mocks/api-banking uvicorn app:app --app-dir demo/mocks/api-banking --port 8103` |
| Entra ID | `uv run --project demo/mocks/entra_id uvicorn app:app --app-dir demo/mocks/entra_id --port 8104` |
| MCP Server | `uv run --project templates/mcp-server --env-file demo/.env.example uvicorn mcp_server.app:app --port 8105` |
| CLI | `uv run demo/chat.py` |

Los servicios HTTP responden en `GET /health`. `demo/.env.example` contiene las direcciones y credenciales ficticias para la ejecución local. El CLI declara su dependencia de la plantilla MCP Client en `chat.py`. El CLI y el Host comparten un proceso.

El MCP Gateway, el MCP Server y los cuatro mocks usan FastAPI. Cada mock publica su documentación en `/docs` y su esquema generado en `/openapi.json`. Los [contratos de la demo](../docs/api_contracts.md) describen los recorridos completos.

## Estado de la demo

- La ruta MCP permite listar las cinco herramientas y ejecutarlas con un token de prueba. Para probarla, inicia el mock de Auth0 con `DEMO_AUTH_JWKS_FILE` apuntando a un archivo con la clave pública de prueba. Proporciona al CLI el token RS256 correspondiente al ejecutar `/tools`, o mediante `DEMO_ACCESS_TOKEN`. El token debe cumplir los [contratos de la demo](../docs/api_contracts.md).
- El MCP Client también se puede usar directamente con `uv run --project templates/mcp-client python -m mcp_client.mcp_client_demo http://127.0.0.1:8100/mcp`. La opción `--tool list_cards` invoca la herramienta.
- Los mocks de Foundry, Auth0 y Entra ID arrancan por separado. Las rutas de conversación e inicio de sesión federado responden `501` hasta que se desarrolle ese recorrido.
