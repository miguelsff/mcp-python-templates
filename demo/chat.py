# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp-client-template"]
#
# [tool.uv.sources]
# mcp-client-template = { path = "../templates/mcp-client", editable = true }
# ///

import argparse
import asyncio
from getpass import getpass
from os import getenv

from config import GATEWAY_URL
from mcp_client.agent_demo import AgentHost, CatalogUnavailableError
from mcp_client.agent_demo.adapters import McpToolCatalog


def show_tools(endpoint: str) -> None:
    token = getenv("DEMO_ACCESS_TOKEN") or getpass("Token de acceso: ")
    host = AgentHost(McpToolCatalog(endpoint, token))
    try:
        tools = asyncio.run(host.list_tools())
    except CatalogUnavailableError:
        print("No se pudo consultar el catálogo. Verifica el token y el Gateway.")
        return
    print(", ".join(tools))


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat local para la demo bancaria.")
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    args = parser.parse_args()
    print(
        "Demo bancaria. Escribe /tools para consultar el catálogo o /salir para terminar."
    )
    while True:
        try:
            command = input("> ").strip()
            match command:
                case "/salir":
                    return
                case "/tools":
                    show_tools(args.gateway_url)
                case _:
                    print("Escribe /tools o /salir.")
        except (EOFError, KeyboardInterrupt):
            return


if __name__ == "__main__":
    main()
