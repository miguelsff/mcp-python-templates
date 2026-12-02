# MCP Client

## Propósito

- Inicializa la sesión MCP con el gateway mediante la configuración de conexión y el token de acceso que proporciona el Host.
- Envía `notifications/initialized` después de completar `initialize`. Después, descubre herramientas con `tools/list` e invócalas con `tools/call`.
- Devuelve al Host el catálogo, los resultados y los errores de las llamadas.

## Límites

- El Host gestiona el inicio de sesión, la conversación y la confirmación de acciones. El cliente MCP se ocupa de la comunicación con el gateway.
- Mantén la configuración y las referencias de desarrollo dentro de esta plantilla. Integra los componentes externos mediante interfaces públicas.

## Verificación

- Verifica la inicialización, el descubrimiento y la invocación con un gateway simulado. Verifica que una denegación del gateway llegue al Host.
- Cuando la plantilla tenga código, documenta en el [README](README.md) los comandos de instalación y pruebas que hayas verificado desde esta carpeta.
