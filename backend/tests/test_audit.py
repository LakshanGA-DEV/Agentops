"""Regressions for defects found by auditing the code."""

import gzip
import math

import pytest

from agentops_server.config import get_settings
from agentops_server.engine.sandbox import ToolError, safe_arithmetic
from agentops_server.netguard import _allowed
from agentops_server.redaction import redact

from .conftest import Api


@pytest.mark.parametrize("address", ["::1", "127.0.0.1", "10.0.0.1", "fd12:3456::1"])
def test_local_model_servers_are_reachable_when_allowed(address):
    assert _allowed(address, True)
    assert not _allowed(address, False)


@pytest.mark.parametrize(
    "address",
    ["169.254.169.254", "100.100.100.200", "fd00:ec2::254", "2002:a9fe:a9fe::", "64:ff9b::a9fe:a9fe"],
)
def test_cloud_metadata_is_refused_in_every_mode(address):
    assert not _allowed(address, True)
    assert not _allowed(address, False)


@pytest.mark.parametrize(
    "key",
    ["userPassword", "dbPassword", "myApiKey", "secretKey", "secret_access_key", "api_secret_key", "pwd", "DB_PWD"],
)
def test_secret_fields_are_redacted(key):
    assert redact({key: "hunter2value"})[key] == "[REDACTED:field]"


@pytest.mark.parametrize("key", ["max_tokens", "input_tokens", "token_count", "tokenizer", "secretary", "keyboard"])
def test_ordinary_fields_are_kept(key):
    assert redact({key: "hunter2value"})[key] == "hunter2value"


@pytest.mark.parametrize("expression", ["1e308*10", "1e999-1e999", "9" * 180 + "/0.5" + "*" + "9" * 10 + "e300"])
def test_arithmetic_never_returns_infinity_or_nan(expression):
    with pytest.raises(ToolError):
        value = safe_arithmetic(expression)
        assert math.isfinite(value)


def _other_tenant(app) -> Api:
    other = Api(app)
    other.signup()
    other.workspace = other.post("/workspaces", {"name": "Other"})["id"]
    other.pid = other.post("/projects", {"workspace_id": other.workspace, "name": "Theirs"})["id"]
    return other


def test_another_projects_prompt_cannot_be_read_or_linked(app, api):
    owner = _other_tenant(app)
    prompt = owner.post(owner.p("/prompts"), {"name": "Private", "template": "PRIVATE-PROMPT-TEXT"})
    config = {"model": "sim-atlas", "provider": "synthetic", "prompt_version_id": prompt["current_version_id"]}
    body = {"name": "Spy", "config": config}
    preview = api.post(api.p("/agents/validate"), body, 200)
    assert not preview["ok"]
    assert "PRIVATE-PROMPT-TEXT" not in str(preview)
    api.call("post", api.p("/agents"), json=body, status=400)


def test_telemetry_is_authenticated_before_the_body_is_parsed(api):
    reply = api.http.post("/api/v1/otlp/v1/traces", content=b"not protobuf", headers={"content-type": "x"})
    assert reply.status_code == 401


def test_a_cut_off_gzip_body_is_refused(api):
    key = api.post(api.p("/api-keys"), {"name": "k", "scopes": ["ingest"]})
    token = key.get("key") or key.get("token")
    body = gzip.compress(b"")[:-4]
    reply = api.http.post(
        "/api/v1/otlp/v1/traces",
        content=body,
        headers={"content-encoding": "gzip", "authorization": f"Bearer {token}"},
    )
    assert reply.status_code == 400


def test_an_oversized_streamed_body_is_refused_not_crashed(api, monkeypatch):
    limit = get_settings().max_body_bytes

    def chunks():
        yield b'{"email":"' + b"a" * limit
        yield b'"}'

    reply = api.http.post("/api/v1/auth/login", content=chunks(), headers={"content-type": "application/json"})
    assert reply.status_code == 413
