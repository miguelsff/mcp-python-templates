# Plantilla MCP Server

`mcp_server.app.create_app` crea una aplicación FastAPI. Recibe las herramientas y la credencial de servicio del Gateway. El SDK de MCP atiende `/mcp` y publica el catálogo. El servidor valida los argumentos y ejecuta la función de cada herramienta.

## Arranque

Desde esta carpeta, ejecuta `uv run uvicorn mcp_server.app:app --port 8105`. `uv` instala las dependencias en el entorno de esta plantilla.

Comprueba el arranque en `http://127.0.0.1:8105/health`. Define `MCP_GATEWAY_SERVICE_TOKEN` para habilitar el acceso del Gateway. Para cargar las cinco herramientas bancarias de ejemplo, define también `BANKING_API_URL` y `BANKING_SERVICE_TOKEN`.
