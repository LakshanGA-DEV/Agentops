"""Background work inside the server process, plus notifications and webhooks.

A thread pool is enough for a single-node deployment. State lives in the database, so unfinished work is detected
after a restart and benchmarks can be resumed. The interface is small enough to move to a queue later.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_scope, utcnow
from .models import Notification, Project, Webhook
from .netguard import guarded_client
from .redaction import redact_text
from .security import decrypt_secret, sign_webhook

log = logging.getLogger("agentops.jobs")
_pool: ThreadPoolExecutor | None = None
inline = False  # tests run jobs in the calling thread

NOTIFICATION_KINDS = {
    "run_failed": "A run failed",
    "evaluation_failed": "A benchmark finished with failing evaluations",
    "security_finding": "A security test found a problem",
    "approval_requested": "An action is waiting for approval",
    "usage_threshold": "Estimated cost passed the threshold",
}
WEBHOOK_EVENTS = ["run.failed", "benchmark.completed", "security.finding", "approval.requested", "approval.decided"]


def submit(function: Callable[..., None], *args: Any) -> None:
    def guarded() -> None:
        try:
            function(*args)
        except Exception:
            log.exception("background job failed", extra={"job": function.__name__})

    if inline:
        guarded()
        return
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(get_settings().worker_threads, thread_name_prefix="agentops-job")
    _pool.submit(guarded)


def shutdown() -> None:
    global _pool
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


def notify(db: Session, project: Project, kind: str, title: str, link: str = "") -> None:
    if project.settings.get("notifications", {}).get(kind, True):
        db.add(Notification(project_id=project.id, kind=kind, title=redact_text(title)[:200], link=link))


def emit(db: Session, project_id: str, event: str, payload: dict[str, Any]) -> None:
    """Queue a webhook delivery for every enabled subscription to this event."""
    hooks = db.scalars(select(Webhook).where(Webhook.project_id == project_id, Webhook.enabled.is_(True)))
    for hook in hooks:
        if event in hook.events:
            submit(deliver_webhook, hook.id, event, payload)


def deliver_webhook(hook_id: str, event: str, payload: dict[str, Any], attempts: int = 3) -> None:
    with session_scope() as db:
        hook = db.get(Webhook, hook_id)
        if hook is None:
            return
        url, secret = hook.url, decrypt_secret(hook.secret_encrypted)
    body = json.dumps({"event": event, "sent_at": utcnow().isoformat(), "data": payload}, default=str).encode()
    status = ""
    for attempt in range(attempts):
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "X-AgentOps-Event": event,
            "X-AgentOps-Timestamp": timestamp,
            "X-AgentOps-Signature": "sha256=" + sign_webhook(secret, timestamp, body),
        }
        try:
            with guarded_client(10) as client:
                response = client.post(url, content=body, headers=headers)
            status = f"HTTP {response.status_code}"
            if response.status_code < 500:
                break
        except Exception as exc:
            status = f"Failed: {exc}"[:200]
        if attempt < attempts - 1 and not inline:
            time.sleep(2**attempt)
    with session_scope() as db:
        hook = db.get(Webhook, hook_id)
        if hook is not None:
            hook.last_status, hook.last_attempt_at = status, utcnow()
