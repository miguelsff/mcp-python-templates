from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from mcp.types import Tool


@dataclass(frozen=True)
class ToolContext:
    subject: str
    session: str
    metadata: dict[str, object]


@dataclass(frozen=True)
class ToolBinding:
    definition: Tool
    execute: Callable[[ToolContext, dict[str, object]], Awaitable[dict[str, object]]]


class ToolExecutionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
