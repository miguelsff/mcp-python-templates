import os
import shutil
import socket
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICES = {
    "foundry": (8101, "demo/mocks/foundry", "app:app"),
    "auth": (8102, "demo/mocks/auth", "app:app"),
    "bank": (8103, "demo/mocks/api-banking", "app:app"),
    "entra": (8104, "demo/mocks/entra_id", "app:app"),
    "gateway": (8100, "templates/mcp-gateway", "mcp_gateway.app:app"),
    "server": (8105, "templates/mcp-server", "mcp_server.app:app"),
}


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture(scope="module")
def services(tmp_path_factory):
    """Arranca procesos propios y recoge los registros HTTP del servidor y de banca."""
    opa = os.getenv("OPA_BIN") or shutil.which("opa")
    if not opa:
        pytest.fail("Instala OPA o define OPA_BIN con la ruta de su ejecutable.")
    for port in [8181, *(service[0] for service in SERVICES.values())]:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                pytest.fail(
                    f"El puerto {port} está ocupado. La prueba requiere los puertos de la demo libres."
                )
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    env.pop("DEMO_AUTH_JWKS_FILE", None)
    env.update(
        line.split("=", 1)
        for line in (ROOT / "demo/.env.example").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    )
    logs = tmp_path_factory.mktemp("mock-services")
    commands = {
        "opa": (
            8181,
            [
                opa,
                "run",
                "--server",
                "--addr",
                "127.0.0.1:8181",
                "demo/policies/authz.rego",
            ],
        )
    }
    for name, (port, project, app) in SERVICES.items():
        # Ejecutar el intérprete directamente permite cerrar el proceso también en Windows.
        python = subprocess.check_output(
            [
                "uv",
                "run",
                "--locked",
                "--project",
                project,
                "python",
                "-c",
                "import sys; print(sys.executable)",
            ],
            cwd=ROOT,
            text=True,
        ).strip()
        command = [python, "-m", "uvicorn", app, "--port", str(port), "--no-use-colors"]
        if project.startswith("demo/"):
            command.extend(["--app-dir", project])
        commands[name] = port, command
    with ExitStack() as stack, httpx.Client(trust_env=False, timeout=1) as http:
        pending = {}
        for name, (port, command) in commands.items():
            log = stack.enter_context((logs / name).open("wb"))
            process = subprocess.Popen(
                command,
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            stack.callback(stop, process)
            pending[name] = (process, port)
        deadline = time.monotonic() + 40
        while pending:
            for name, (process, port) in pending.copy().items():
                if process.poll() is not None or time.monotonic() > deadline:
                    pytest.fail(
                        f"Falló el arranque de {name}.\n{(logs / name).read_text(errors='replace')}"
                    )
                try:
                    if http.get(f"http://127.0.0.1:{port}/health").is_success:
                        del pending[name]
                except httpx.TransportError:
                    pass
            if pending:
                time.sleep(0.1)
        yield logs
