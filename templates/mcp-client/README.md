# Plantilla MCP Client

`mcp_client.client.connect` abre e inicializa una sesión MCP sobre HTTP. Recibe la dirección del servidor y el token de acceso. La sesión permite descubrir herramientas e invocarlas.

`agent_demo` contiene el Host y su puerto de catálogo. `mcp_client_demo` muestra el uso directo del cliente desde la terminal.

## Verificación

Desde esta carpeta, ejecuta `uv run python -m mcp_client.mcp_client_demo --help`. `uv` instala las dependencias en el entorno de esta plantilla.
