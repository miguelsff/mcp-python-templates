# Arquitectura de alto nivel

Las tres plantillas Python permiten conectar una aplicación con herramientas mediante el *Model Context Protocol* (MCP) y controlar qué operaciones puede ejecutar cada usuario. La demo aplicará estas plantillas a un chat de atención de fraude con tarjetas. El cliente de la entidad conversará desde la terminal con datos ficticios. Una vez instaladas las dependencias, todo el recorrido funcionará en un equipo, sin Internet ni Docker. Esta es la arquitectura prevista para la [demo local](../README.md) y su [caso de uso](use_case.md).

## Componentes y recorrido de una solicitud

```mermaid
flowchart TD
    subgraph App["Proceso local de la demo"]
        CLI["Chat de terminal"] <-->|Turnos y confirmaciones| Host["MCP Host"]
        Host --> Client["MCP Client"]
    end
    Persona["Cliente de la entidad"] --> CLI
    CLI -->|Abrir acceso| Nav["Navegador"]
    Nav <-->|Redirecciones de acceso| Auth0["Auth0 simulado"]
    Nav -->|Ingresar credenciales ficticias| Entra["Entra ID simulado"]
    Auth0 <-->|Canje OIDC| Entra
    Host <-->|Canje de código| Auth0
    Host <-->|Turnos y propuestas de herramientas| Foundry["Foundry simulado"]
    Client -->|Solicitud con token| Gateway["MCP Gateway"]
    Gateway -->|Consultar claves públicas| Auth0
    Gateway <-->|Consulta y decisión| OPA["OPA local"]
    Gateway -->|Llamada permitida| Server["MCP Server"]
    Server -->|HTTP directo| Banco["api-banking"]
```

### Secuencia de acceso y presentación de un reclamo

```mermaid
---
config:
  sequence:
    wrap: true
    width: 120
    actorMargin: 30
    mirrorActors: false
---
sequenceDiagram
    participant CLI
    participant Host as Host con cliente MCP
    participant Nav as Navegador
    participant Auth0 as Auth0 simulado
    participant Entra as Entra ID simulado
    participant Foundry as Foundry simulado
    participant GW as MCP Gateway
    participant OPA
    participant Server as MCP Server
    participant API as API bancaria

    Note over CLI,Entra: Inicio de sesión federado
    CLI->>Host: Iniciar sesión
    Host->>Host: Preparar PKCE y abrir callback local
    Host-->>CLI: Entregar URL de autorización
    CLI->>Nav: Abrir URL
    Nav->>Auth0: GET /authorize
    Auth0-->>Nav: Redirigir al tenant ficticio de Entra ID
    Nav->>Entra: GET /{tenant}/oauth2/v2.0/authorize
    Entra-->>Nav: Mostrar formulario de acceso
    Nav->>Entra: POST /demo/login con credenciales ficticias
    Entra-->>Nav: Redirigir con código de Entra ID
    Nav->>Auth0: GET /login/callback
    Auth0->>Entra: POST /{tenant}/oauth2/v2.0/token
    Entra-->>Auth0: Devolver token de identidad
    Auth0->>Auth0: Validar identidad y asignar permisos
    Auth0-->>Nav: Redirigir con código de Auth0
    Nav->>Host: GET /callback en 127.0.0.1
    Host->>Auth0: POST /oauth/token con código y verificador PKCE
    Auth0-->>Host: Devolver token de identidad y token de acceso
    Host->>Host: Validar identidad y guardar sesión
    Host-->>Nav: Confirmar acceso
    Host->>GW: Inicializar MCP con el token
    GW->>GW: Validar el token de acceso de Auth0
    GW-->>Host: Confirmar inicialización
    Host->>GW: notifications/initialized y luego tools/list
    GW-->>Host: Devolver catálogo de herramientas
    Host-->>CLI: Mostrar chat listo

    Note over CLI,API: Presentación de un reclamo sobre un cargo ya seleccionado
    CLI->>Host: Solicitar reclamo sobre el cargo
    Host->>Foundry: Enviar turno, historial y herramientas
    Foundry-->>Host: Proponer create_claim
    Host-->>CLI: Mostrar el cargo y pedir confirmación
    CLI->>Host: Comunicar confirmación del usuario
    Host->>GW: tools/call create_claim con token y clave de idempotencia
    GW->>GW: Validar el token de acceso de Auth0
    GW->>OPA: POST /v1/data/demo/authz/allow
    Note over GW,OPA: Titular, permisos, herramienta y cargo
    OPA-->>GW: Devolver decisión
    alt OPA permite la operación
        GW->>Server: Invocar herramienta con titular y sesión verificados
        Server->>API: POST /v1/claims
        Note over Server,API: Titular, sesión, cargo y clave de idempotencia
        API->>API: Verificar titularidad y registrar reclamo
        API-->>Server: 201 con referencia del reclamo
        Server-->>GW: Devolver resultado MCP
        GW-->>Host: Entregar comprobante
    else OPA deniega la operación
        GW-->>Host: 403 policy_denied
    end
    Host->>Foundry: Entregar resultado o denegación con tool_call_id
    Foundry-->>Host: Redactar respuesta al cliente
    Host-->>CLI: Mostrar resultado
```

| Ubicación prevista | Responsabilidad |
| --- | --- |
| `demo/chat.py` | Interfaz de terminal. Llama al Host en el mismo proceso. El comando inicial `/tools` consulta el catálogo MCP. |
| `templates/mcp-client/src/mcp_client/agent_demo/` | Contiene el Host. El diseño prevé que gestione el acceso, la sesión, el historial y las propuestas de Foundry. |
| `templates/mcp-client/` | Usa el token que le entrega el Host para descubrir e invocar herramientas a través del gateway. |
| `templates/mcp-gateway/` | Verifica el token, consulta a Open Policy Agent (OPA) y aplica su decisión. Solo reenvía las llamadas permitidas y transmite el resultado al cliente MCP. |
| `templates/mcp-server/src/mcp_server/` | Publica y ejecuta herramientas MCP. El módulo `banking_tools.py` llama directamente a `api-banking` mediante HTTP. |
| `demo/mocks/` | Contiene las aplicaciones de Foundry, Auth0, Microsoft Entra ID y `api-banking`. Cada aplicación tiene su propio proceso Uvicorn. |
| `demo/` | Conecta las plantillas con esos simuladores y aporta la política que evalúa OPA. OPA se ejecuta localmente como motor de políticas. |

Consulta el [arranque local](../demo/README.md) para conocer los comandos y el estado de cada recorrido.

## APIs que necesita la demo

Los esquemas OpenAPI, los ejemplos y el recorrido de cada llamada desde el CLI se describen en los [contratos de las APIs de la demo](api_contracts.md).

| Interfaz | Quién la usa | Qué debe ofrecer |
| --- | --- | --- |
| Conversación de Foundry (mock) | MCP Host | Recibir el turno, el contexto y las herramientas disponibles. Devolver texto o proponer una herramienta con sus argumentos. Al recibir el resultado, formular la respuesta al cliente. |
| Autorización OAuth (Auth0 simulado) | Navegador, MCP Host y MCP Gateway | Delegar el acceso en Entra ID, emitir tokens para el Host y la API protegida, y publicar las claves públicas. |
| Federación OpenID Connect (Entra ID simulado) | Navegador y Auth0 simulado | Verificar las credenciales ficticias en el navegador. Emitir un token de identidad para Auth0. |
| Herramientas MCP | MCP Client, a través del gateway | Descubrir las herramientas del servidor e invocarlas. Devolver el resultado de la ejecución o la denegación del gateway. |
| Decisión de acceso de OPA | MCP Gateway | Evaluar la identidad verificada, la operación y el recurso solicitado. Devolver la decisión de permitir o denegar. |
| Operaciones bancarias (mock) | MCP Server | Ofrecer las consultas y acciones de la tabla siguiente. Un solo simulador conserva los datos de la sesión para que un bloqueo o un nuevo reclamo se refleje en consultas posteriores. |

El mock de **Microsoft Foundry** usa el historial del chat y datos ficticios para responder directamente las preguntas de orientación sobre plazos, contracargos, documentación, phishing, canales de emergencia, reposición y opciones ante un reclamo resuelto. El Host valida las propuestas de herramientas y pide confirmación mediante el CLI antes de bloquear una tarjeta o presentar un reclamo. [Referencia de Microsoft sobre llamadas a funciones](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/function-calling)

### Operaciones de la API bancaria simulada

| Capacidad | Resultado observable |
| --- | --- |
| Listar tarjetas | Muestra las tarjetas del cliente con una referencia enmascarada y su estado. Permite identificar cuál se desea bloquear. |
| Consultar movimientos | Muestra los movimientos del cliente y la referencia del cargo que puede reclamar. |
| Consultar reclamos | Devuelve los reclamos del cliente y su estado. |
| Bloquear una tarjeta | Aplica el bloqueo definitivo a la tarjeta elegida y devuelve su estado actualizado. |
| Presentar un reclamo | Registra el reclamo sobre el cargo elegido y devuelve la referencia para consultarlo después. |

En las operaciones personales, el gateway transmite al servidor la identidad verificada. La API bancaria usa esa identidad para limitar la consulta o el cambio a los recursos de su titular. Si OPA deniega una llamada, el gateway devuelve la denegación al CLI a través del cliente MCP. La herramienta y la API bancaria quedan sin ejecutar.

## Recorridos que validan la arquitectura

1. **Cargo desconocido.** El cliente pregunta cuánto tiempo tiene para reclamar y Foundry responde directamente. Ante «¿Y cuánto demoran en responder?», Foundry usa el historial para dar el plazo de respuesta del mismo trámite.
2. **Tarjeta robada.** El cliente identifica su tarjeta y el CLI le pide que confirme el bloqueo de esa tarjeta. Si cancela, el recorrido termina antes de invocar el bloqueo. Si confirma y OPA permite la llamada, el servidor solicita el bloqueo a la API bancaria. El CLI comunica el resultado. Si el cliente pregunta por el costo de reposición, Foundry responde directamente.
3. **Presentación denegada.** Para este recorrido se usa un cliente ficticio con permiso de consulta y sin permiso para presentar reclamos. El cliente revisa sus movimientos, elige un cargo y confirma que desea reclamar. OPA deniega la presentación y el gateway detiene la llamada. El CLI le indica al cliente que el reclamo no se presentó. La lista de reclamos sigue igual y el cliente puede preguntar por el plazo.

Ante una pregunta sobre préstamos o tipo de cambio, el chat explica que atiende fraude con tarjetas y termina ese turno sin invocar herramientas bancarias.
