"""Roles and what each may do. The interface renders this same table, so it cannot drift from enforcement."""

from __future__ import annotations

ROLES = ["owner", "admin", "researcher", "developer", "reviewer", "viewer"]
_ALL = set(ROLES)
_LEAD = {"owner", "admin"}
_BUILD = _LEAD | {"researcher", "developer"}

PERMISSIONS: dict[str, tuple[str, set[str]]] = {
    "project.read": ("View runs, traces, results and analytics", _ALL),
    "data.export": ("Export datasets, results and reports", _ALL - {"viewer"}),
    "agent.write": ("Create and change agents and prompts", _BUILD),
    "run.execute": ("Run agents, benchmarks and security suites", _BUILD),
    "dataset.write": ("Create and change datasets", _BUILD),
    "evaluator.write": ("Create and change evaluators", _BUILD),
    "experiment.write": ("Create and change experiments", _LEAD | {"researcher"}),
    "review.write": ("Add human reviews and record remediation", _LEAD | {"researcher", "reviewer"}),
    "approval.decide": ("Approve or reject sensitive actions", _LEAD | {"reviewer"}),
    "apikey.manage": ("Create and revoke API keys", _LEAD | {"developer"}),
    "credential.manage": ("Add and remove provider credentials", _LEAD),
    "evaluator.code": ("Create evaluators that execute code", _LEAD),
    "settings.write": ("Change project and workspace settings", _LEAD),
    "data.delete": ("Delete runs, datasets and projects", _LEAD),
    "member.manage": ("Invite, change and remove members", _LEAD),
    "audit.read": ("Read the audit history", _LEAD),
}


def role_can(role: str, permission: str) -> bool:
    return role in PERMISSIONS[permission][1]


def matrix() -> list[dict[str, object]]:
    return [
        {"key": key, "description": text, "roles": [r for r in ROLES if r in allowed]}
        for key, (text, allowed) in PERMISSIONS.items()
    ]
