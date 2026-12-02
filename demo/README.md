# Demo local de atención de fraude con tarjetas

El MCP Server ejecuta las cinco herramientas de `banking_tools.py` y llama a `api-banking` mediante HTTP. Por ejemplo, `list_cards` ejecuta `GET /v1/cards`. El Gateway consulta a OPA antes de reenviar cada llamada a una herramienta. La API bancaria aplica las reglas de titularidad y conserva el estado en memoria por titular y sesión.

## Arranque

Instala [OPA](https://www.openpolicyagent.org/docs) para usar la política de ejemplo. Ejecuta cada comando desde la raíz del repositorio en su propia terminal. `uv` resuelve las dependencias de cada servicio en el entorno que corresponde a su `pyproject.toml`.

| Componente | Comando |
| --- | --- |
| OPA | `opa run --server --addr 127.0.0.1:8181 demo/policies/authz.rego` |
| MCP Gateway | `uv run --project templates/mcp-gateway --env-file demo/.env.example uvicorn mcp_gateway.app:app --port 8100` |
| Foundry | `uv run --project demo/mocks/foundry uvicorn app:app --app-dir demo/mocks/foundry --port 8101` |
| Auth0 | `uv run --project demo/mocks/auth --env-file demo/.env.example uvicorn app:app --app-dir demo/mocks/auth --port 8102` |
| API bancaria | `uv run --project demo/mocks/api-banking --env-file demo/.env.example uvicorn app:app --app-dir demo/mocks/api-banking --port 8103` |
| Entra ID | `uv run --project demo/mocks/entra_id --env-file demo/.env.example uvicorn app:app --app-dir demo/mocks/entra_id --port 8104` |
| MCP Server | `uv run --project templates/mcp-server --env-file demo/.env.example uvicorn mcp_server.app:app --port 8105` |
| CLI | `uv run demo/chat.py` |

Los servicios HTTP responden en `GET /health`. `demo/.env.example` contiene las direcciones y credenciales ficticias para la ejecución local. El CLI declara su dependencia de la plantilla MCP Client en `chat.py`. El CLI y el Host comparten un proceso.

El MCP Gateway, el MCP Server y los cuatro mocks usan FastAPI. Cada mock publica su documentación en `/docs` y su esquema generado en `/openapi.json`. Los [contratos de la demo](../docs/api_contracts.md) describen los recorridos completos.

## Estado de la demo

- La ruta MCP permite listar las cinco herramientas y ejecutarlas con un token de prueba. Para probarla, inicia el mock de Auth0 con `DEMO_AUTH_JWKS_FILE` apuntando a un archivo con la clave pública de prueba. Proporciona al CLI el token RS256 correspondiente al ejecutar `/tools`, o mediante `DEMO_ACCESS_TOKEN`. El token debe cumplir los [contratos de la demo](../docs/api_contracts.md).
- El MCP Client también se puede usar directamente con `uv run --project templates/mcp-client python -m mcp_client.mcp_client_demo http://127.0.0.1:8100/mcp`. La opción `--tool list_cards` invoca la herramienta.
- Foundry responde por HTTP con texto o con una propuesta de herramienta. Por ejemplo, «¿cuánto tiempo tengo para reclamar?» devuelve el plazo ficticio de 30 días. «¿Y cuánto demoran en responder?» devuelve el plazo de 10 días cuando el historial incluye la primera pregunta. «Me robaron la tarjeta» propone listar tarjetas y «bloquea la que termina en 4242» selecciona una tarjeta de la lista recibida.
- El formulario de Entra ID acepta las cuentas ficticias `operativo@demo.example` con contraseña `demo-operativo` y `consulta@demo.example` con contraseña `demo-consulta`. El flujo empieza en `/authorize` de Auth0. Entra ID autentica la cuenta y Auth0 emite tokens para el Host y el gateway. La cuenta operativa puede presentar reclamos y la de consulta puede leerlos.
- Cada emisor genera su clave RS256 al arrancar. Los códigos duran cinco minutos y se canjean una sola vez. Los tokens duran una hora. Ejecuta una instancia de cada mock con un solo proceso para conservar el estado en memoria. Si reinicias un emisor, inicia sesión de nuevo. `DEMO_AUTH_JWKS_FILE` permite publicar claves públicas de prueba adicionales.
- La conversación y el inicio de sesión se pueden probar por HTTP. Su integración interactiva en el CLI y el Host sigue pendiente.

## Pruebas

Ejecuta las pruebas de cada mock desde la raíz del repositorio.

```console
uv run --project demo/mocks/foundry pytest -q demo/mocks/foundry
uv run --project demo/mocks/entra_id pytest -q demo/mocks/entra_id
uv run --project demo/mocks/auth pytest -q demo/mocks/auth
uv run --project demo/mocks/api-banking pytest -q demo/mocks/api-banking
```

Para verificar los recorridos completos, deja libres los puertos 8100 a 8105 y 8181. Instala OPA 1.x en el `PATH` o asigna la ruta de su ejecutable a `OPA_BIN`. La prueba inicia los siete servicios locales y los cierra al terminar.

```console
uv run --project demo/mocks/auth pytest -q demo/tests
```

Un recorrido envía a Foundry una conversación con orientación, selección y resultado de herramienta. El otro sigue las redirecciones de acceso con ambas cuentas e inicializa MCP. Verifica el comprobante del reclamo operativo y su reintento. Para la cuenta de consulta comprueba el `403`, la lista de reclamos vacía y cero llamadas al servidor MCP y a banca durante el intento de escritura.
