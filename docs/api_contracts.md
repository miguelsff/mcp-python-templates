# Contratos de las APIs de la demo

El CLI presenta la interfaz del MCP Host. El Host y el CLI comparten un proceso. El Host controla la sesión y el historial, conversa con Foundry y usa el cliente MCP para consultar datos personales o ejecutar operaciones bancarias. El módulo `banking_tools.py` del servidor MCP llama directamente a `api-banking` mediante HTTP. Los cuatro contratos OpenAPI 3.1 definen los campos, códigos HTTP y ejemplos de los mocks. [Diagrama de secuencia](architecture.md#secuencia-de-acceso-y-presentación-de-un-reclamo)

| Contrato | Consumidor | Dirección local de ejemplo |
| --- | --- | --- |
| [Foundry](contracts/foundry.yaml) | MCP Host | `http://127.0.0.1:8101/openai/v1/chat/completions` |
| [Auth0](contracts/oauth.yaml) | Navegador para autorizar, Host para canjear el código, Host y gateway para verificar firmas | `http://127.0.0.1:8102` |
| [API bancaria simulada](contracts/banking.yaml), `demo/mocks/api-banking/` | Servidor MCP | `http://127.0.0.1:8103` |
| [Microsoft Entra ID](contracts/idp.yaml) | Navegador para ingresar credenciales y Auth0 para el canje federado | `http://127.0.0.1:8104` |

Los puertos, identidades, importes y plazos son datos de ejemplo para un solo equipo. Los mocks usan direcciones de loopback. El estado bancario y las claves de idempotencia pertenecen a la sesión del titular.

Los mocks implementan los recorridos HTTP de acceso federado y conversación. Las pruebas de integración ejercitan ambos recorridos con un cliente de prueba. La gestión de esos turnos desde el Host y el CLI está pendiente. [Ejecución y pruebas locales](../demo/README.md#pruebas)

## 1. Iniciar sesión y descubrir las herramientas

1. **Host a Auth0.** El Host prepara `state`, `nonce` y el reto PKCE `S256`. Abre temporalmente `GET /callback` en un puerto libre de `127.0.0.1` y entrega al CLI la URL de `GET /authorize`. El CLI abre el navegador. La solicitud pide un código para `demo-mcp-host` y un token de acceso con audiencia `http://127.0.0.1:8100/mcp`. [OAuth con PKCE en Auth0](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow-with-pkce)
2. **Auth0 a Entra ID.** Auth0 usa el descubrimiento OIDC del tenant ficticio `11111111-1111-4111-8111-111111111111` y redirige el navegador a su endpoint `authorize`, con otro `state` y otro `nonce`. El usuario ingresa sus credenciales ficticias en el formulario local de Entra ID. Si son válidas, el navegador vuelve a `GET /login/callback` de Auth0 con el código federado. Auth0 comprueba el estado, se autentica ante el endpoint `token` de Entra ID para canjear el código y valida el token de identidad. [Endpoints OIDC de Entra ID](https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc) · [Federación OIDC de Auth0](https://auth0.com/docs/authenticate/identity-providers/enterprise-identity-providers/oidc)
3. **Auth0 a Host.** Auth0 devuelve otro código y el `state` original al callback local del Host. El Host valida el estado y envía a `POST /oauth/token` el código de Auth0, la URI original y el verificador PKCE. Auth0 asigna los permisos del titular y crea un `sid` nuevo. El Host verifica el token de identidad de Auth0, guarda la sesión en memoria y entrega el token de acceso al cliente MCP.

Cada emisor expone claves públicas para verificar sus tokens. Auth0 valida la firma, el emisor, el tenant, la audiencia, el vencimiento y el `nonce` del token de identidad de Entra ID. El Host aplica las mismas comprobaciones al token de identidad de Auth0, salvo la del tenant. La contraseña ficticia se ingresa únicamente en el formulario de Entra ID. Las credenciales de las dos cuentas de prueba figuran en los ejemplos de `POST /demo/login`. [Contrato de Entra ID](contracts/idp.yaml)

| Cuenta ficticia | Sujeto en Entra ID | Titular y perfil en Auth0 | Permisos bancarios | Datos iniciales |
| --- | --- | --- | --- | --- |
| `operativo@demo.example` | `entra-operativo` | `cust-01`, `operativo` | `bank:read bank:write` | Tarjeta `card-101` terminada en 4242. Cargos `txn-101` de 79.90 PEN en Tienda Río y `txn-102` de 18.00 PEN en Mercado Norte. Lista de reclamos vacía. |
| `consulta@demo.example` | `entra-consulta` | `cust-02`, `consulta` | `bank:read` | Cargo `txn-202` de 42.50 PEN en Librería Sur. Lista de reclamos vacía. |

El cliente MCP abre la conexión con `http://127.0.0.1:8100/mcp` y envía `Authorization: Bearer <access_token>` en cada solicitud. El gateway verifica la firma RS256 con las claves públicas de `GET /.well-known/jwks.json` de Auth0. Comprueba el emisor `http://127.0.0.1:8102/`, el vencimiento y la audiencia exacta del gateway antes de usar `sub`, `sid` y `scope`. Los tokens de identidad tienen audiencias distintas. El de Entra ID identifica al cliente federado de Auth0. El de Auth0 identifica al Host como destinatario. [Validación de tokens de acceso en Auth0](https://auth0.com/docs/secure/tokens/access-tokens/validate-access-tokens)

El cliente completa `initialize` y `notifications/initialized` antes de enviar `tools/list`. Ambos perfiles descubren las cinco herramientas, incluida `create_claim`. El gateway comprueba los permisos de cada `tools/call`, lo que permite demostrar la denegación después de que el cliente confirma. [Herramientas MCP, revisión 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## 2. Del catálogo MCP a los endpoints bancarios

Cada nombre de herramienta coincide con el `operationId` de banca. El Host copia el nombre, la descripción y el `inputSchema` de cada herramienta en la definición de función que envía a Foundry. Los argumentos son objetos JSON. Solo admiten los campos de la tabla, todos obligatorios cuando se indican.

| Herramienta MCP | Argumentos de ejemplo | Operación de banca | Permiso |
| --- | --- | --- | --- |
| `list_cards` | `{}` | `GET /v1/cards` | `bank:read` |
| `list_transactions` | `{}` | `GET /v1/transactions` | `bank:read` |
| `list_claims` | `{}` | `GET /v1/claims` | `bank:read` |
| `block_card` | `{"card_id":"card-101"}` | `PUT /v1/cards/{card_id}/block` | `bank:write` |
| `create_claim` | `{"transaction_id":"txn-101"}` | `POST /v1/claims` | `bank:write` |

El Host envía el historial, las herramientas disponibles y el modelo `demo-fraud` a Foundry. La respuesta contiene texto final o una propuesta en `choices[0].message.tool_calls[0]`. El Host valida el nombre y decodifica `function.arguments` como objeto JSON conforme al esquema de la herramienta. Cuando solo necesita comunicar el resultado al cliente, envía `tools: []`. En el siguiente turno vuelve a ofrecer el catálogo. [Chat Completions de Foundry](https://learn.microsoft.com/en-us/azure/foundry/reference/rest/chat-create-chat-completion)

El mock de Foundry responde las consultas de orientación con datos ficticios. El historial le permite distinguir el plazo de presentación del plazo de respuesta. En estos turnos, Foundry devuelve el texto al Host con `finish_reason: stop` y el CLI lo muestra.

Para las dos acciones de escritura, el Host verifica el recurso elegido según la última consulta de tarjetas o movimientos. El CLI muestra ese recurso y recoge la confirmación. Para bloquear, muestra la tarjeta enmascarada e indica que el bloqueo es definitivo. Para reclamar, muestra el comercio, la fecha, el importe y la moneda. Si la referencia no aparece en la consulta del titular, el Host solicita otra selección mediante el CLI. La confirmación vale para esa acción y ese recurso. Si cambia la selección, el Host cierra la propuesta como cancelada y solicita otra confirmación.

Una vez confirmado el cargo `txn-101`, el cliente MCP puede enviar la siguiente llamada. El Host genera `intent-101` al recibir la confirmación y la conserva para los reintentos de esa intención. La clave viaja en los metadatos de MCP y el servidor la copia a la cabecera bancaria `Idempotency-Key`.

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "method": "tools/call",
  "params": {
    "name": "create_claim",
    "arguments": {"transaction_id": "txn-101"},
    "_meta": {"demo.example/idempotency-key": "intent-101"}
  }
}
```

## 3. Autorizar la llamada y devolver el resultado

El gateway consulta a OPA con `POST /v1/data/demo/authz/allow`. Dentro de `input` envía `sub` y `scope` obtenidos del emisor, el nombre de la herramienta y el identificador de la tarjeta o del cargo. Para las listas envía `null` como recurso. Solo `{"result":true}` permite el envío al servidor MCP. Una decisión explícita `false` produce HTTP `403` en el gateway. [API de decisiones de OPA](https://www.openpolicyagent.org/docs/rest-api)

En la llamada interna al servidor, el gateway construye de nuevo las cabeceras `X-Demo-Subject` y `X-Demo-Session` a partir de `sub` y `sid`. Descarta cualquier valor de identidad recibido del cliente. El servidor autentica al gateway con una credencial de servicio propia de ese enlace. Para llamar a banca usa otra credencial de servicio Bearer. En las operaciones personales, banca acepta las dos cabeceras del servidor autenticado, filtra las listas por titular y sesión, y comprueba la titularidad antes de modificar datos. El token de usuario solo circula entre el cliente MCP, el gateway y OAuth.

El servidor devuelve el resultado bancario a través de MCP. En un éxito, `result.structuredContent` contiene el objeto de banca. Un error de herramienta usa `result.isError: true` y comunica el código bancario. El Host agrega al historial el mensaje original del asistente y un mensaje `tool`. En este último, `content` es un objeto serializado como texto JSON y `tool_call_id` identifica la propuesta de Foundry. El identificador JSON-RPC solo correlaciona la solicitud MCP con su respuesta.

| Resultado | Contenido de ejemplo para Foundry | Comportamiento del Host y del CLI |
| --- | --- | --- |
| Éxito bancario | `{"status":"ok","data":{"claim_id":"clm-101","transaction_id":"txn-101","status":"submitted"}}` | Comunica el comprobante devuelto. Para un bloqueo exige el estado `blocked`. |
| Confirmación cancelada | `{"status":"cancelled"}` | Cierra la propuesta antes de invocar MCP. El turno siguiente puede continuar. |
| OPA deniega el primer envío | `{"status":"denied","code":"policy_denied"}` | Informa que la acción no se ejecutó. El gateway devuelve `403` antes de llamar al servidor. |
| Token inválido, vencido o de otra audiencia | `{"status":"error","code":"invalid_token"}` | El gateway devuelve `401` y detiene el envío. El Host pide iniciar una sesión nueva mediante el CLI. |
| Claves de Auth0 requeridas u OPA indisponibles, o decisión ausente | `{"status":"error","code":"authorization_unavailable"}` | El gateway devuelve `503` antes del envío. El CLI informa que la operación está indisponible. |
| Referencia inexistente o ajena | `{"status":"error","code":"not_found"}` | Comunica que el recurso no está disponible. Banca devuelve el mismo `404` en ambos casos. |
| Respuesta de una escritura perdida después del envío | `{"status":"unknown","code":"outcome_unknown"}` | Informa que el resultado está pendiente. Conserva la acción y su clave para reintentar dentro de la misma sesión. |

Por ejemplo, si OPA deniega el reclamo sobre `txn-202` propuesto con `call-202`, el Host incorpora este mensaje al historial antes de pedir a Foundry el texto para el cliente.

```json
{
  "role": "tool",
  "tool_call_id": "call-202",
  "content": "{\"status\":\"denied\",\"code\":\"policy_denied\"}"
}
```

Si se pierde la respuesta tras crear un reclamo, el reintento usa la misma clave, el mismo cargo y la misma sesión. Banca responde `201` al crear y `200` al devolver el comprobante original. La creación y el registro de la clave forman una sola operación, incluso con solicitudes simultáneas. Una clave ya asociada a otro cargo produce `409 idempotency_conflict`. Un error de autorización en un reintento deja pendiente el resultado del primer envío. Para el bloqueo, repetir el `PUT` devuelve el estado de la misma tarjeta.

## Criterios de verificación

Cada recorrido comienza con los datos iniciales del perfil indicado. Las pruebas de integración deberán observar las llamadas al servidor MCP y al mock bancario para verificar dónde termina cada operación.

| Recorrido | Secuencia y resultado esperado |
| --- | --- |
| Acceso con ambas cuentas | Ingresar en Entra ID desde el navegador. Completar los dos canjes y abrir MCP. Comprobar que el token de Auth0 identifica al titular esperado y que el gateway devuelve el catálogo. |
| Credenciales incorrectas o cancelación | Entra ID responde con el formulario de error o con `access_denied`, respectivamente. El Host queda sin sesión y el cliente MCP aún no se conecta. |
| Estado, código o verificador inválido | Alterar el `state` en cada tramo por separado. Reutilizar cada código después de canjearlo. Probar un verificador PKCE incorrecto en Auth0. Ninguno de estos intentos debe abrir una sesión nueva. |
| Token vencido o con audiencia incorrecta | Enviar el token al gateway. Esperar `401` y cero llamadas a OPA, al servidor MCP y a banca para esa solicitud. |
| Cargo desconocido | Con cualquiera de los perfiles, preguntar cuánto tiempo hay para reclamar. Luego preguntar «¿Y cuánto demoran en responder?». Comprobar que Foundry distingue ambos plazos y que hay cero llamadas a herramientas en esos turnos. |
| Tarjeta robada | Con `operativo`, listar tarjetas, seleccionar la terminada en 4242 y confirmar. Esperar un bloqueo de `card-101`, estado `blocked` en el resultado y en la lista posterior. Preguntar por la reposición y comprobar que Foundry informa el costo ficticio directamente. |
| Reclamo autorizado | Con `operativo`, elegir `txn-101` y confirmar. OPA permite la llamada. El servidor invoca `POST /v1/claims`, banca devuelve `201` con `clm-101` y el CLI muestra esa referencia. |
| Reclamo denegado | Con `consulta`, guardar la lista de reclamos, elegir `txn-202` y confirmar. Cuando OPA deniega, el gateway devuelve `403`. Comprobar **cero** llamadas al servidor MCP y a banca para crear el reclamo, y la misma lista de reclamos. Foundry responde directamente la siguiente pregunta sobre el plazo. |
| Cancelación y cambio de recurso | Cancelar el bloqueo o el reclamo en el CLI y comprobar que el Host cierra la propuesta con su identificador. Debe haber cero llamadas MCP para esa escritura. Un cambio de recurso exige una nueva confirmación. |
| Turno fuera de alcance | Preguntar por préstamos o tipo de cambio. Esperar una respuesta sobre los límites del chat y cero llamadas a herramientas bancarias en ese turno. |
| Titularidad y autorización | Como `operativo`, intentar reclamar `txn-202` en una prueba directa de la herramienta. Esperar el mismo error que para un cargo inexistente. Con OPA indisponible, esperar `503` y cero llamadas al servidor MCP o banca para esa operación. |
| Reclamo con respuesta perdida | Como `operativo`, confirmar `txn-101` y perder la respuesta después de que banca guarde `clm-101`. Reintentar con `intent-101`. Esperar la misma referencia y exactamente un elemento en `list_claims`. Dos envíos simultáneos con esa clave también deben producir un solo reclamo. |
| Clave reutilizada para otro cargo | Después de registrar `txn-101`, enviar `txn-102` con la misma clave en una prueba del contrato bancario. Esperar `409 idempotency_conflict` y un solo reclamo para `txn-101`. |

Este comando valida la estructura OpenAPI de los cuatro archivos desde la raíz del proyecto con `uv`.

```console
uvx --from openapi-spec-validator openapi-spec-validator --schema 3.1.0 docs/contracts/foundry.yaml docs/contracts/oauth.yaml docs/contracts/idp.yaml docs/contracts/banking.yaml
```
