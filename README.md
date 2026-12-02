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

Los cuatro mocks funcionan por HTTP. Foundry reconoce consultas de fraude y propone herramientas bancarias. El acceso federado con Entra ID y Auth0 entrega un token que el gateway acepta para consultar datos y ejecutar operaciones autorizadas por OPA. El CLI admite `/tools` con un token proporcionado por el usuario. La integración del acceso y la conversación en el Host sigue pendiente. [Pruebas de los recorridos locales](demo/README.md#pruebas)
