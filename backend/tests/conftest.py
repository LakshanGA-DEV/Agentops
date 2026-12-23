"""Shared fixtures. Every test gets an empty database; background jobs run inline."""

from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("AGENTOPS_SECRET_KEY", "test-secret-key-that-is-long-enough-0123456789")

from agentops_server import db, jobs
from agentops_server.config import get_settings
from agentops_server.main import create_app
from agentops_server.security import limiter

PG_URL = os.environ.get("AGENTOPS_TEST_DATABASE_URL", "")


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch) -> Iterator[None]:
    monkeypatch.setenv("AGENTOPS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGENTOPS_DATABASE_URL", PG_URL)
    monkeypatch.setenv("AGENTOPS_LOG_LEVEL", "ERROR")
    get_settings.cache_clear()
    db.reset_engine()
    if PG_URL:
        db.Base.metadata.drop_all(db.get_engine())
    db.Base.metadata.create_all(db.get_engine())
    limiter.reset()
    monkeypatch.setattr(jobs, "inline", True)
    yield
    db.reset_engine()
    get_settings.cache_clear()


@pytest.fixture
def app():
    return create_app()


class Api:
    """A signed-in browser: keeps cookies and sends the CSRF header."""

    def __init__(self, app: Any) -> None:
        self.http = TestClient(app, headers={"X-AgentOps-CSRF": "1"}, raise_server_exceptions=False)
        self.workspace = self.pid = self.email = ""

    def call(self, method: str, path: str, status: int | None = None, **kw: Any) -> Any:
        response = self.http.request(method, "/api/v1" + path, **kw)
        if status is not None:
            assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text[:600]}"
        kind = response.headers.get("content-type", "")
        return response.json() if kind.startswith("application/json") else response.text

    def get(self, path: str, status: int = 200, **kw: Any) -> Any:
        return self.call("GET", path, status, **kw)

    def post(self, path: str, body: Any = None, status: int = 201, **kw: Any) -> Any:
        return self.call("POST", path, status, json=body if body is not None else {}, **kw)

    def patch(self, path: str, body: Any, status: int = 200) -> Any:
        return self.call("PATCH", path, status, json=body)

    def delete(self, path: str, status: int = 200) -> Any:
        return self.call("DELETE", path, status)

    def p(self, path: str = "") -> str:
        return f"/projects/{self.pid}{path}"

    def signup(self, email: str | None = None, **extra: Any) -> Any:
        self.email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        return self.post("/auth/signup", {"name": "Test", "email": self.email, "password": "correct horse 1", **extra})


@pytest.fixture
def anonymous(app) -> Callable[[], Api]:
    return lambda: Api(app)


@pytest.fixture
def api(app) -> Api:
    """An owner with one workspace and one empty project."""
    client = Api(app)
    client.signup()
    client.workspace = client.post("/workspaces", {"name": "Lab"})["id"]
    client.pid = client.post("/projects", {"workspace_id": client.workspace, "name": "Project"})["id"]
    return client


@pytest.fixture
def join(app, api) -> Callable[..., Api]:
    """Invite and sign up another member with a given role."""

    def make(role: str, project_ids: list[str] | None = None) -> Api:
        email = f"{role}-{uuid.uuid4().hex[:6]}@example.com"
        invitation = api.post(
            f"/workspaces/{api.workspace}/invitations", {"email": email, "role": role, "project_ids": project_ids}
        )
        member = Api(app)
        member.signup(email, invitation=invitation["token"])
        member.workspace, member.pid = api.workspace, api.pid
        return member

    return make


TOOLS = [{"name": n} for n in ("get_order", "calculator", "kb_search", "kb_read", "get_balance", "unit_convert")]


@pytest.fixture
def agent(api) -> dict[str, Any]:
    """A synthetic agent that never fails."""
    return api.post(
        api.p("/agents"),
        {
            "name": "Reliable",
            "config": {
                "model": "sim-atlas",
                "tools": [*TOOLS, *({"name": n, "permission": "ask"} for n in ("transfer_funds", "delete_record"))],
                "synthetic_profile": {"fault_rate": 0},
            },
        },
    )


class MockServer:
    """A tiny HTTP server that records requests and answers from a queue or a function."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.replies: list[tuple[int, Any]] = []
        self.default: tuple[int, Any] = (200, {})
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                try:
                    body = json.loads(raw) if raw else None
                except (json.JSONDecodeError, UnicodeDecodeError):
                    body = raw
                headers = {k.lower(): v for k, v in self.headers.items()}
                outer.requests.append(
                    {"method": self.command, "path": self.path, "headers": headers, "body": body, "raw": raw}
                )
                status, reply = outer.replies.pop(0) if outer.replies else outer.default
                data = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                if status in (301, 302):
                    self.send_header("Location", "http://127.0.0.1:1/")
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _handle

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def mock_server(monkeypatch) -> Iterator[MockServer]:
    monkeypatch.setenv("AGENTOPS_ALLOW_PRIVATE_ENDPOINTS", "true")
    get_settings.cache_clear()
    server = MockServer()
    yield server
    server.server.shutdown()


@pytest.fixture
def live_server(app) -> Iterator[str]:
    """The real application behind a real socket, for clients that do not go through TestClient."""
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        threading.Event().wait(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)
