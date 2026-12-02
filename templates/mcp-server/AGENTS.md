# MCP Server

## Propósito

- Publica el nombre, la descripción y el esquema de entrada de cada herramienta mediante `tools/list`.
- En `tools/call`, valida los argumentos según el esquema publicado. Delega la ejecución en el servicio correspondiente y devuelve el resultado MCP.

## Límites

- El servidor publica y ejecuta las herramientas. El gateway decide si permite cada llamada. El servicio correspondiente aplica sus reglas de negocio.
- Mantén la configuración y las referencias de desarrollo dentro de esta plantilla. Integra los componentes externos mediante interfaces públicas.

## Verificación

- Verifica que el catálogo publique los esquemas esperados. Verifica que los argumentos válidos lleguen al servicio y que los inválidos detengan la llamada.
- Cuando la plantilla tenga código, documenta en el [README](README.md) los comandos de instalación y pruebas que hayas verificado desde esta carpeta.
