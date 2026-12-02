from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from hmac import compare_digest
from os import getenv
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

from mcp_server.banking_tools import banking_tools
from mcp_server.tools import ToolBinding, ToolContext, ToolExecutionError

if TYPE_CHECKING:
    from starlette.types import Receive, Scope, Send


async def health(_: Request) -> JSONResponse:
    return JSONResponse({"service": "mcp-server", "status": "ok"})


def create_app(bindings: Sequence[ToolBinding], gateway_token: str | None) -> FastAPI:
    tools = {binding.definition.name: binding for binding in bindings}
    if len(tools) != len(bindings):
        raise ValueError("El servidor requiere nombres de herramientas únicos.")
    server = Server("mcp-server-template")
    transport = StreamableHTTPSessionManager(server, json_response=True, stateless=True)

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [binding.definition for binding in tools.values()]

    @server.call_tool()
    async def call_tool(
        name: str, arguments: dict[str, object]
    ) -> dict[str, object] | types.CallToolResult:
        context = server.request_context
        headers = (
            context.request.headers if isinstance(context.request, Request) else {}
        )
        subject = headers.get("X-Demo-Subject")
        session = headers.get("X-Demo-Session")
        metadata = (
            context.meta.model_dump(exclude_none=True)
            if context.meta is not None
            else {}
        )
        try:
            if not subject or not session:
                raise ToolExecutionError(
                    "invalid_request", "Faltan el titular o la sesión del Gateway."
                )
            if name not in tools:
                raise ToolExecutionError(
                    "not_found", "La herramienta no está registrada."
                )
            return await tools[name].execute(
                ToolContext(subject, session, metadata), arguments
            )
        except ToolExecutionError as error:
            details = {"code": error.code, "message": str(error)}
            return types.CallToolResult(
                content=[
                    types.TextContent(
                        type="text", text=json.dumps(details, ensure_ascii=False)
                    )
                ],
                structuredContent=details,
                isError=True,
            )

    class McpResponse(Response):
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            await transport.handle_request(scope, receive, send)

    async def mcp(request: Request) -> Response:
        expected = f"Bearer {gateway_token}".encode() if gateway_token else b""
        received = request.headers.get("Authorization", "").encode()
        if not expected or not compare_digest(received, expected):
            return JSONResponse(
                {"code": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return McpResponse()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        async with transport.run():
            yield

    app = FastAPI(title="MCP Server", openapi_url=None, lifespan=lifespan)
    app.add_api_route("/health", health, methods=["GET", "HEAD"])
    app.add_api_route("/mcp", mcp, methods=["POST", "GET", "HEAD", "DELETE"])
    return app


def configured_app() -> FastAPI:
    banking_url = getenv("BANKING_API_URL")
    gateway_token = getenv("MCP_GATEWAY_SERVICE_TOKEN")
    if not banking_url:
        return create_app([], gateway_token)
    banking_token = getenv("BANKING_SERVICE_TOKEN")
    if not banking_token or not gateway_token:
        raise ValueError("Configura BANKING_SERVICE_TOKEN y MCP_GATEWAY_SERVICE_TOKEN.")
    return create_app(banking_tools(banking_url, banking_token), gateway_token)


app = configured_app()
