from dataclasses import dataclass

import httpx
from mcp.shared.exceptions import McpError

from mcp_client.agent_demo import CatalogUnavailableError
from mcp_client.client import connect


@dataclass(frozen=True)
class McpToolCatalog:
    endpoint: str
    access_token: str

    async def list_tool_names(self) -> list[str]:
        try:
            async with connect(self.endpoint, self.access_token) as session:
                result = await session.list_tools()
        except* (httpx.HTTPError, McpError, TimeoutError) as error:
            raise CatalogUnavailableError(
                "No se pudo consultar el catálogo MCP."
            ) from error
        return [tool.name for tool in result.tools]
