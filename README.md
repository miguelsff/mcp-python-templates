# mcp-python-templates

Plantillas en Python para que los programadores desarrollen e integren componentes MCP con rapidez, siguiendo los lineamientos de la organización.

La demo local permitirá entender y probar el flujo completo desde un chat en la terminal.

## Flujo previsto

**CLI → MCP Host → MCP Client → MCP Gateway → MCP Server → API bancaria simulada**

El CLI abre el navegador para iniciar sesión. El mock de Auth0 delega la autenticación al mock de Microsoft Entra ID, donde el cliente ingresa sus credenciales ficticias. Auth0 emite el token de acceso para el gateway.

El MCP Host mantiene la sesión, conversa con el mock de Foundry y usa el cliente MCP para invocar herramientas. El gateway verifica el token y consulta a Open Policy Agent (OPA). Si OPA permite la operación, el servidor MCP llama a la API bancaria simulada. El resultado vuelve al chat. [Arquitectura y diagrama de secuencia](docs/architecture.md)

## Ejecución local

Cada plantilla y cada mock tiene su propio proyecto de `uv`. Consulta los [comandos de arranque de la demo](demo/README.md) para iniciar cada servicio en su propio proceso y entorno.

## Estado del proyecto

El repositorio contiene la estructura ejecutable de las tres plantillas y los cuatro mocks. La ruta MCP hasta la API bancaria ya permite consultar datos y ejecutar operaciones. La conversación con Foundry y el inicio de sesión federado están pendientes.
