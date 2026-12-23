"""Regressions for defects found by auditing the code."""

import contextlib
import gzip
import math
import threading

import pytest
from sqlalchemy import select

from agentops_server import db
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


def _membership(owner, client):
    members = owner.get(f"/workspaces/{owner.workspace}/members")["members"]
    return next(m["id"] for m in members if m["email"] == client.email)


def test_an_admin_limited_to_some_projects_cannot_widen_access(api, join):
    owner = api
    hidden = owner.post("/projects", {"workspace_id": owner.workspace, "name": "Hidden"})["id"]
    admin = join("admin", [owner.pid])
    admin_id = _membership(owner, admin)
    base = f"/workspaces/{owner.workspace}"
    admin.patch(f"{base}/members/{admin_id}", {"all_projects": True}, status=403)
    admin.patch(f"{base}/members/{admin_id}", {"project_ids": [owner.pid, hidden]}, status=403)
    admin.post(f"{base}/invitations", {"email": "x@example.com", "role": "admin"}, status=403)
    admin.post(f"{base}/invitations", {"email": "y@example.com", "role": "viewer", "project_ids": [hidden]}, status=403)
    admin.post(f"{base}/invitations", {"email": "z@example.com", "role": "viewer", "project_ids": [owner.pid]})
    admin.get(f"/projects/{hidden}", status=404)
    assert all(e["project_id"] != hidden for e in admin.get(f"{base}/audit")["items"])


def test_only_an_owner_can_change_which_projects_an_owner_sees(api, join):
    admin = join("admin")
    owner_id = _membership(api, api)
    admin.patch(f"/workspaces/{api.workspace}/members/{owner_id}", {"project_ids": []}, status=403)


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "http://127.0.0.1:9/secret"},
        {"properties": {"a": {"$ref": "file:///etc/passwd"}}},
        {"prefixItems": [{"$dynamicRef": "https://example.com/s.json"}]},
    ],
)
def test_a_schema_cannot_make_the_server_fetch_anything(schema):
    from agentops_server import schemas

    assert "local" in schemas.problem(schema)


def test_local_schema_references_still_work():
    from agentops_server import schemas

    schema = {"$defs": {"n": {"type": "integer"}}, "properties": {"a": {"$ref": "#/$defs/n"}}}
    assert schemas.problem(schema) is None
    assert not list(schemas.validator(schema).iter_errors({"a": 1}))
    assert list(schemas.validator(schema).iter_errors({"a": "x"}))


def test_hostile_input_is_refused_with_a_client_error_not_a_crash(api):
    auth = {"authorization": "Bearer " + api.post(api.p("/api-keys"), {"name": "k", "scopes": ["ingest"]})["token"]}

    def send(events):
        body = {"schema_version": "1.0", "events": events}
        return api.http.post("/api/v1/ingest/events", json=body, headers=auth)

    event = {"run_id": "r1", "event_id": "e1", "timestamp": "2026-01-01T00:00:00Z", "span_id": "s1"}
    reply = send([{**event, "type": "span.end", "data": {"usage": {"input_tokens": 2**70}}}])
    assert reply.status_code == 200 and len(reply.json()["rejected"]) == 1
    reply = send([{**event, "type": "span.start", "timestamp": "0001-01-01T00:00:00+05:00"}])
    assert reply.status_code in (400, 422) or reply.json()["rejected"]

    deep = "[" * 100_000 + "]" * 100_000
    reply = api.http.post(
        "/api/v1/otlp/v1/traces",
        content='{"resourceSpans":' + deep + "}",
        headers={**auth, "content-type": "application/json"},
    )
    assert reply.status_code == 400
    for name, content in (("a.csv", "input\n" + "a" * 200_000), ("a.jsonl", '{"input":' + deep + "}")):
        reply = api.http.post("/api/v1" + api.p("/datasets/validate"), json={"filename": name, "content": content})
        assert reply.status_code < 500, name


@pytest.mark.parametrize("value", ["=1+1", " =1+1", "\n@cmd", "\uff1dSUM(A1)", "  -2"])
def test_csv_cells_that_look_like_formulas_are_quoted(value):
    from agentops_server.reports import csv_safe

    assert csv_safe(value) == "'" + value


def test_dataset_tags_are_safe_in_csv_export(api):
    dataset = api.post(api.p("/datasets"), {"name": "d", "cases": [{"input": "q", "tags": ["=HYPERLINK(1)"]}]})
    assert "'=HYPERLINK(1)" in api.get(api.p(f"/datasets/{dataset['id']}/export?format=csv"))


def _race(action, times=2):
    threads = [threading.Thread(target=action) for _ in range(times)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)


def test_two_approvals_at_once_run_the_action_only_once(api, agent, monkeypatch):
    from agentops_server.api import governance
    from agentops_server.engine import runs

    run = api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Transfer 50 from ACC-101 to ACC-102."}, 202)
    [item] = api.get(api.p("/approvals?status=pending"))["items"]
    load, resume = governance.owned, runs.Runtime.resume
    both_loaded, resumed = threading.Barrier(2), []

    def slow_load(*args):
        found = load(*args)
        both_loaded.wait(10)
        return found

    def counted(self):
        resumed.append(self.run.id)
        resume(self)

    monkeypatch.setattr(governance, "owned", slow_load)
    monkeypatch.setattr(runs.Runtime, "resume", counted)
    codes = []
    body = {"decision": "approved", "payload_hash": item["payload_hash"]}
    path = "/api/v1" + api.p(f"/approvals/{item['id']}/decide")
    _race(lambda: codes.append(api.http.post(path, json=body).status_code))
    assert sorted(codes) == [200, 409]
    assert len(resumed) == 1
    assert run["id"]


def test_two_resumes_at_once_run_the_action_only_once(api, agent, monkeypatch):
    from agentops_server.engine import runs
    from agentops_server.models import Approval

    api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Transfer 50 from ACC-101 to ACC-102."}, 202)
    with db.session_scope() as session:
        approval = session.scalar(select(Approval))
        approval.status, run_id = "approved", approval.run_id
    resume, both_in, resumed = runs.Runtime.__init__, threading.Barrier(2), []

    def slow_start(self, *args, **kwargs):
        with contextlib.suppress(threading.BrokenBarrierError):
            both_in.wait(2)
        resume(self, *args, **kwargs)
        resumed.append(1)

    monkeypatch.setattr(runs.Runtime, "__init__", slow_start)
    _race(lambda: runs.resume_run(run_id))
    assert len(resumed) == 1
