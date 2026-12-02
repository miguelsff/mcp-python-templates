from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class ToolCatalog(Protocol):
    async def list_tool_names(self) -> Sequence[str]: ...


class CatalogUnavailableError(Exception):
    """El Host no pudo obtener el catálogo de herramientas."""


@dataclass(frozen=True)
class AgentHost:
    """Coordina las operaciones del Host que expone la demo de terminal."""

    catalog: ToolCatalog

    async def list_tools(self) -> Sequence[str]:
        return await self.catalog.list_tool_names()
