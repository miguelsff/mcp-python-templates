from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def connect(
    endpoint: str, access_token: str
) -> AsyncGenerator[ClientSession, None]:
    """Abre e inicializa una sesión MCP con el token que proporciona el Host."""
    async with (
        httpx.AsyncClient(
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
            trust_env=False,
        ) as http_client,
        streamable_http_client(endpoint, http_client=http_client) as (
            reader,
            writer,
            _,
        ),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        yield session
