import argparse
import asyncio
import json
from getpass import getpass
from os import getenv

from mcp_client.client import connect


async def run(
    endpoint: str, token: str, tool: str | None, arguments: dict[str, object]
) -> None:
    async with connect(endpoint, token) as session:
        result = (
            await session.call_tool(tool, arguments)
            if tool is not None
            else await session.list_tools()
        )
        print(result.model_dump_json(by_alias=True, exclude_none=True, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Descubre o invoca herramientas MCP.")
    parser.add_argument("endpoint")
    parser.add_argument("--tool")
    parser.add_argument("--arguments", default="{}")
    args = parser.parse_args()
    try:
        arguments = json.loads(args.arguments)
    except json.JSONDecodeError:
        parser.error("--arguments debe contener JSON válido.")
    if not isinstance(arguments, dict):
        parser.error("--arguments debe contener un objeto JSON.")
    token = getenv("DEMO_ACCESS_TOKEN") or getpass("Token de acceso: ")
    asyncio.run(run(args.endpoint, token, args.tool, arguments))


if __name__ == "__main__":
    main()
