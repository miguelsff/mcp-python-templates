# mcp-python-templates

## Estructura del repositorio

- [`templates/`](templates/) contiene las plantillas Python de MCP Client, MCP Gateway y MCP Server.
- [`demo/`](demo/) integra las plantillas con el caso de uso bancario. Mantén allí la configuración, los simuladores y las políticas de ejemplo.
- Mantén las dependencias de cada plantilla y de cada mock en su propio `pyproject.toml`. El CLI declara sus dependencias en `demo/chat.py`.
- Consulta la [arquitectura](docs/architecture.md) y los [contratos de la demo](docs/api_contracts.md) si cambias la integración. Los esquemas OpenAPI están en [`docs/contracts/`](docs/contracts/).

## Trabajo con las plantillas

- Lee el `AGENTS.md` de cada plantilla antes de editarla.
- Consulta al usuario antes de elegir o cambiar un framework o tomar una decisión de arquitectura que afecte a las plantillas.
- Mantén cada plantilla lista para copiarse completa a un repositorio propio. Usa interfaces públicas para integrar sus componentes.
- Guarda dentro de cada plantilla las instrucciones y los archivos que necesite para instalarse y verificarse por separado.
- Si cambias una interfaz que usa la demo, verifica el contrato y actualiza la documentación de integración correspondiente.
