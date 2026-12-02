# MCP Gateway

## Propósito

- Valida la firma, el emisor, la audiencia y el vencimiento del token de acceso antes de usar la identidad o los permisos.
- Antes de cada `tools/call`, consulta a Open Policy Agent (OPA) con la identidad verificada, los permisos, la herramienta y el recurso, si corresponde.
- Reenvía la llamada al servidor MCP solo si OPA la permite de forma explícita. Devuelve al cliente el resultado del servidor.

## Límites

- Devuelve un error ante un token inválido, una denegación o una decisión de acceso no disponible. Detén el reenvío en esos casos.
- El gateway controla el acceso. El servidor MCP ejecuta las herramientas.
- Mantén la configuración y las referencias de desarrollo dentro de esta plantilla. Integra los componentes externos mediante interfaces públicas.

## Verificación

- Verifica el reenvío de una llamada permitida. Verifica que el servidor reciba cero llamadas ante un token inválido, una denegación o una decisión no disponible.
- Cuando la plantilla tenga código, documenta en el [README](README.md) los comandos de instalación y pruebas que hayas verificado desde esta carpeta.
