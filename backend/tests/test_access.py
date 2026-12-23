"""Authentication, CSRF, roles, tenant isolation, credentials, API keys and settings."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agentops_server import db
from agentops_server.config import get_settings
from agentops_server.models import ApiKey, AuthSession, Benchmark, Project, ProviderCredential, Run
from agentops_server.permissions import PERMISSIONS, ROLES


def test_sign_up_sign_in_sign_out(anonymous):
    api = anonymous()
    api.get("/auth/me", 401)
    api.signup("Person@Example.com")
    assert api.get("/auth/me")["user"]["email"] == "person@example.com"
    assert "password_hash" not in str(api.get("/auth/me"))
    cookie = api.http.cookies.jar._cookies["testserver.local"]["/"]["agentops_session"]
    assert cookie.has_nonstandard_attr("HttpOnly")
    api.post("/auth/logout", status=200)
    api.get("/auth/me", 401)
    api.post("/auth/login", {"email": "person@example.com", "password": "wrong"}, 401)
    api.post("/auth/login", {"email": "PERSON@example.com", "password": "correct horse 1"}, 200)
    api.get("/auth/me")


def test_weak_input_is_refused_without_echoing_it(anonymous):
    api = anonymous()
    reply = api.post("/auth/signup", {"name": "a", "email": "a@b.co", "password": "short"}, 422)
    assert "short" not in str(reply).replace("shorter", "")
    api.post("/auth/signup", {"name": "a", "email": "not-an-email", "password": "correct horse 1"}, 422)
    api.post("/auth/signup", {"name": "a", "email": "a@b.co", "password": "aaaaaaaaaaaa"}, 422)


def test_sign_in_is_rate_limited(anonymous):
    api = anonymous()
    body = {"email": "x@example.com", "password": "nope"}
    codes = [api.http.post("/api/v1/auth/login", json=body).status_code for _ in range(12)]
    assert codes == [401] * 10 + [429] * 2


def test_csrf_header_is_required(api):
    del api.http.headers["X-AgentOps-CSRF"]
    assert api.post("/workspaces", {"name": "x"}, 403)["error"]["code"] == "csrf"
    api.get("/auth/me")


def test_expired_session(api):
    with db.session_scope() as session:
        session.scalar(select(AuthSession)).expires_at -= timedelta(days=30)
    api.get("/auth/me", 401)


def test_password_change_ends_other_sessions(api, anonymous):
    other = anonymous()
    other.post("/auth/login", {"email": api.email, "password": "correct horse 1"}, 200)
    api.post("/auth/password", {"current": "wrong", "new": "battery staple 2"}, 400)
    api.post("/auth/password", {"current": "correct horse 1", "new": "battery staple 2"}, 200)
    api.get("/auth/me")
    other.get("/auth/me", 401)


def test_closed_signup_still_allows_invited_people(api, anonymous, monkeypatch):
    token = api.post(f"/workspaces/{api.workspace}/invitations", {"email": "new@example.com"})["token"]
    monkeypatch.setenv("AGENTOPS_ALLOW_SIGNUP", "false")
    get_settings.cache_clear()
    assert anonymous().call(
        "POST", "/auth/signup", 403, json={"name": "a", "email": "a@b.co", "password": "correct horse 1"}
    )
    guest = anonymous()
    guest.signup("new@example.com", invitation=token)
    assert guest.get("/auth/me")["workspaces"][0]["role"] == "viewer"
    anonymous().call("POST", "/auth/invitations/preview", 404, json={"token": token})  # single use


def test_invitation_is_bound_to_its_email(api, anonymous):
    token = api.post(f"/workspaces/{api.workspace}/invitations", {"email": "right@example.com"})["token"]
    wrong = anonymous()
    wrong.signup("wrong@example.com")
    wrong.post("/auth/invitations/accept", {"token": token}, 403)


# ---------------------------------------------------------------- isolation


def test_another_tenant_sees_nothing(api, agent, anonymous):
    """Every project route answers 404 to a stranger, exactly as if the project did not exist."""
    stranger = anonymous()
    stranger.signup()
    run = api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Calculate 1 + 1."}, 202)
    checked = 0
    ids = {"project_id": api.pid, "agent_id": agent["id"], "run_id": run["id"]}
    for path, methods in api.http.app.openapi()["paths"].items():
        if "{project_id}" not in path:
            continue
        for method in methods:
            url = path
            for name, value in ids.items():
                url = url.replace("{" + name + "}", value)
            url = url.replace("{", "").replace("}", "")
            response = stranger.http.request(method.upper(), url, json={})
            # A body can be refused before the project is looked up; that reveals nothing about it.
            assert response.status_code in (404, 422), (method, path, response.status_code)
            checked += response.status_code == 404
    assert checked > 45


def test_objects_from_another_project_are_not_reachable(api, agent):
    second = api.post("/projects", {"workspace_id": api.workspace, "name": "Second"})["id"]
    first, api.pid = api.pid, second
    api.get(api.p(f"/agents/{agent['id']}"), 404)
    dataset = api.post(api.p("/datasets"), {"name": "D", "cases": [{"input": "a", "expected": "b"}]})
    body = {
        "name": "B",
        "dataset_version_id": dataset["current_version_id"],
        "configurations": [{"agent_id": agent["id"]}],
    }
    api.post(api.p("/benchmarks"), body, 404)
    api.pid = first
    api.post(api.p("/benchmarks"), body, 404)


def test_project_restricted_member(api, join):
    second = api.post("/projects", {"workspace_id": api.workspace, "name": "Second"})["id"]
    member = join("developer", [second])
    member.get(f"/projects/{second}")
    member.get(f"/projects/{api.pid}", 404)
    assert [p["name"] for p in member.get("/auth/me")["workspaces"][0]["projects"]] == ["Second"]


def test_suspended_member_loses_access(api, join):
    member = join("developer")
    member.get(member.p())
    people = api.get(f"/workspaces/{api.workspace}/members")["members"]
    target = next(p for p in people if p["email"] == member.email)
    api.patch(f"/workspaces/{api.workspace}/members/{target['id']}", {"status": "suspended"})
    member.get(member.p(), 404)


# ---------------------------------------------------------------- roles

PROBES = {
    "agent.write": ("POST", "/agents", {"name": "New", "config": {}}),
    "run.execute": ("POST", "/evaluators/test", {"type": "exact_match", "output": "a", "expected": "a"}),
    "dataset.write": ("POST", "/datasets", {"name": "New", "cases": []}),
    "evaluator.write": ("POST", "/evaluators/defaults", {}),
    "experiment.write": ("POST", "/experiments", {"title": "New"}),
    "apikey.manage": ("POST", "/api-keys", {"name": "New"}),
    "credential.manage": ("POST", "/credentials", {"provider": "openai", "label": "x", "secret": "k" * 20}),
    "settings.write": ("PATCH", "", {"description": "x"}),
    "data.delete": ("POST", "/retention/apply", {}),
    "data.export": ("GET", "/export/summary.csv", None),
    "project.read": ("GET", "/runs", None),
    "approval.decide": ("POST", "/approvals/none/decide", {"decision": "approved", "payload_hash": "x"}),
    "review.write": ("POST", "/runs/none/pin", {}),
}


@pytest.mark.parametrize("role", [r for r in ROLES if r != "owner"])
def test_enforcement_matches_the_published_matrix(api, join, role):
    member = join(role)
    for permission, (method, path, body) in PROBES.items():
        status = member.http.request(method, "/api/v1" + member.p(path), json=body).status_code
        allowed = role in PERMISSIONS[permission][1]
        assert (status != 403) == allowed, (role, permission, status)


def test_member_management_rules(api, join):
    admin, viewer = join("admin"), join("viewer")
    base = f"/workspaces/{api.workspace}"
    people = {p["email"]: p for p in api.get(f"{base}/members")["members"]}
    owner = people[api.email]
    viewer.get(f"{base}/audit", 403)
    assert viewer.get(f"{base}/members")["invitations"] == []
    admin.patch(f"{base}/members/{owner['id']}", {"role": "viewer"}, 403)
    admin.patch(f"{base}/members/{people[viewer.email]['id']}", {"role": "owner"}, 403)
    admin.post(f"{base}/invitations", {"email": "o@example.com", "role": "owner"}, 403)
    assert "at least one" in api.patch(f"{base}/members/{owner['id']}", {"role": "admin"}, 409)["error"]["message"]
    assert "at least one" in api.delete(f"{base}/members/{owner['id']}", 409)["error"]["message"]
    api.patch(f"{base}/members/{people[admin.email]['id']}", {"role": "owner"})
    api.patch(f"{base}/members/{owner['id']}", {"role": "admin"})
    actions = [e["action"] for e in admin.get(f"{base}/audit")["items"]]
    assert {"member.invited", "member.joined", "member.updated"} <= set(actions)


def test_agent_can_be_limited_to_some_roles(api, agent, join):
    api.patch(api.p(f"/agents/{agent['id']}"), {"execute_roles": ["owner", "researcher"]})
    path = api.p(f"/agents/{agent['id']}/runs")
    join("developer").post(path, {"input": "Calculate 1 + 1."}, 403)
    join("researcher").post(path, {"input": "Calculate 1 + 1."}, 202)


# ---------------------------------------------------------------- credentials and keys


def test_credentials_are_encrypted_and_never_returned(api, mock_server):
    secret = "sk-very-secret-value-1234"
    created = api.post(
        api.p("/credentials"),
        {"provider": "openai_compatible", "label": "local", "base_url": mock_server.url, "secret": secret},
    )
    assert created["secret_hint"] == "…1234"
    assert created["status"] == "untested"  # not shown as connected before a real test
    for text in (str(created), str(api.get(api.p("/integrations")))):
        assert secret not in text
        assert "secret_encrypted" not in text
    with db.session_scope() as session:
        assert secret not in session.scalar(select(ProviderCredential)).secret_encrypted
    path = api.p(f"/credentials/{created['id']}")
    mock_server.replies = [(401, {"error": {"message": "no"}}), (200, {"data": [{"id": "m"}]})]
    assert api.post(path + "/test", status=200)["status"] == "failed"
    good = api.post(path + "/test", status=200)
    assert (good["status"], good["models"]) == ("connected", ["m"])
    # Changing the address must not send the stored key somewhere new.
    assert "again" in api.patch(path, {"base_url": "https://evil.example.com"}, 400)["error"]["message"]
    api.delete(path)


def test_api_key_lifecycle(api, anonymous):
    created = api.post(api.p("/api-keys"), {"name": "ci", "scopes": ["ingest"]})
    token = created["token"]
    listed = api.get(api.p("/api-keys"))["items"][0]
    assert "token" not in listed
    assert "key_hash" not in listed
    assert token.startswith(listed["prefix"])
    with db.session_scope() as session:
        assert token not in session.scalar(select(ApiKey)).key_hash
    agent = anonymous().http
    headers = {"Authorization": f"Bearer {token}"}
    event = {
        "event_id": "e1",
        "type": "run.start",
        "timestamp": "2026-01-01T00:00:00Z",
        "run_id": "r1",
        "data": {"agent": "a"},
    }
    batch = {"schema_version": "1.0", "events": [event]}
    assert agent.post("/api/v1/ingest/events", json=batch).status_code == 401
    assert agent.post("/api/v1/ingest/events", json=batch, headers=headers).status_code == 200
    assert agent.get("/api/v1/ingest/runs/r1", headers=headers).status_code == 403  # missing scope
    assert agent.get("/api/v1" + api.p("/runs"), headers=headers).status_code == 401  # keys are not sessions
    used = api.get(api.p("/api-keys"))["items"][0]
    assert (used["request_count"], used["event_count"]) == (2, 1) or used["event_count"] == 1
    assert used["last_used_at"]
    api.delete(api.p(f"/api-keys/{created['id']}"))
    assert agent.post("/api/v1/ingest/events", json=batch, headers=headers).status_code == 401


# ---------------------------------------------------------------- settings, retention, system


def test_settings_persist_and_validate(api):
    settings = api.get(api.p())["settings"]
    settings["privacy"]["retention_days"] = 30
    settings["privacy"]["redaction"]["custom_patterns"] = [r"EMP-\d+"]
    settings["notifications"]["run_failed"] = False
    api.patch(api.p(), {"settings": settings})
    assert api.get(api.p())["settings"] == settings
    settings["privacy"]["redaction"]["custom_patterns"] = ["("]
    assert "Invalid pattern" in api.patch(api.p(), {"settings": settings}, 422)["error"]["message"]
    test = api.post(api.p("/redaction/test"), {"text": "EMP-42 a@b.co", "redaction": {"emails": True}}, 200)
    assert test["result"] == "EMP-42 [REDACTED:email]"


def test_retention_removes_only_old_unpinned_runs(api, agent):
    ids = [api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Calculate 1 + 1."}, 202)["id"] for _ in range(3)]
    with db.session_scope() as session:
        for run_id in ids[:2]:
            session.get(Run, run_id).started_at -= timedelta(days=200)
        session.get(Run, ids[1]).pinned = True
    assert api.get(api.p("/retention"))["would_delete"] == 1
    assert api.post(api.p("/retention/apply"), status=200)["deleted"] == 1
    api.get(api.p(f"/runs/{ids[0]}"), 404)
    api.get(api.p(f"/runs/{ids[1]}"))


def test_deleting_a_project_needs_its_name_and_removes_everything(api, agent):
    api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Calculate 1 + 1."}, 202)
    api.post(api.p("/datasets/builtin/arithmetic"))
    version = api.get(api.p("/datasets"))["items"][0]["current_version_id"]
    api.post(
        api.p("/benchmarks"),
        {"name": "B", "dataset_version_id": version, "trials": 1, "configurations": [{"agent_id": agent["id"]}]},
        202,
    )
    api.post(api.p("/delete"), {"confirm": "wrong"}, 400)
    api.post(api.p("/delete"), {"confirm": "Project"}, 200)
    api.get(api.p(), 404)
    with db.session_scope() as session:
        for model in (Project, Run, Benchmark):
            assert session.scalar(select(model)) is None


def test_webhooks_are_signed(api, agent, mock_server):
    import hashlib
    import hmac

    hook = api.post(api.p("/webhooks"), {"url": mock_server.url + "/hook", "events": ["approval.requested"]})
    secret = hook["secret"]
    assert "secret" not in str(api.get(api.p("/webhooks"))["items"]).replace("secret_", "")
    api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Transfer 5 from ACC-101 to ACC-102."}, 202)
    sent = mock_server.requests[0]
    payload = sent["headers"]["x-agentops-timestamp"].encode() + b"." + sent["raw"]
    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    assert sent["headers"]["x-agentops-signature"] == expected
    assert sent["body"]["event"] == "approval.requested"
    assert api.post(api.p(f"/webhooks/{hook['id']}/test"), status=200)["last_status"] == "HTTP 200"


def test_errors_do_not_leak_internals(api, monkeypatch):
    from agentops_server import analytics

    def explode(*_a, **_k):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(analytics, "load_runs", explode)
    reply = api.get(api.p("/analytics/overview"), 500)
    assert "Reference" in reply["error"]["message"]
    assert "secret internal" not in str(reply)


def test_oversized_requests_are_refused(api, monkeypatch):
    api.post(api.p("/datasets"), {"name": "x", "description": "y" * 6_000_000}, 413)

    def chunks():
        for _ in range(7):
            yield b"z" * 1_000_000

    # The framework reports a body it could not finish reading as 400. What matters is that reading stops.
    assert api.http.post("/api/v1" + api.p("/datasets"), content=chunks()).status_code in (400, 413)


def test_security_headers_and_health(api):
    response = api.http.get("/api/v1/health")
    assert response.json()["status"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
