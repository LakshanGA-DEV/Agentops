"""Secret and personal-data redaction, applied before anything is stored or logged.

Redaction is pattern based. It reduces accidental capture; it cannot promise that every possible
secret format is recognised. Projects can add their own patterns, or switch payload capture off.
"""

from __future__ import annotations

from typing import Any

import regex

from .secret_patterns import hide_cards, hide_phones, hide_secrets, is_secret_name

REGEX_TIMEOUT = 0.25

_EMAIL = regex.compile(r"\b[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,253}\.[A-Za-z]{2,}\b")


def compile_custom(pattern: str) -> Any:
    """Compile a user pattern, raising ValueError with a readable message when it is invalid."""
    if len(pattern) > 500:
        raise ValueError("Pattern is longer than 500 characters")
    try:
        return regex.compile(pattern)
    except regex.error as exc:
        raise ValueError(f"Invalid pattern: {exc}") from exc


def redact_text(text: str, rules: dict[str, Any] | None = None) -> str:
    rules = rules or {}
    text = hide_secrets(text)
    if rules.get("cards", True):
        text = hide_cards(text)
    if rules.get("emails", False):
        text = _EMAIL.sub("[REDACTED:email]", text)
    if rules.get("phones", False):
        text = hide_phones(text)
    for raw in rules.get("custom_patterns", []) or []:
        try:
            text = regex.sub(raw, "[REDACTED:custom]", text, timeout=REGEX_TIMEOUT)
        except TimeoutError:
            # Fail closed: a rule that cannot finish must not let the text through.
            return "[REDACTED:custom pattern timed out]"
    return text


def redact(value: Any, rules: dict[str, Any] | None = None, _depth: int = 0) -> Any:
    """Return a redacted copy of any JSON-like value."""
    if _depth > 40:
        return "[TRUNCATED:too deeply nested]"
    if isinstance(value, str):
        return redact_text(value, rules)
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if isinstance(key, str) and is_secret_name(key) and item not in (None, "", [], {}):
                out[key] = "[REDACTED:field]"
            else:
                out[str(key)] = redact(item, rules, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item, rules, _depth + 1) for item in value]
    return value


def limit_size(value: Any, max_chars: int = 20_000) -> Any:
    """Truncate very large strings so a single span cannot dominate storage."""
    if isinstance(value, str) and len(value) > max_chars:
        return value[:max_chars] + f"… [TRUNCATED:{len(value) - max_chars} characters]"
    if isinstance(value, dict):
        return {k: limit_size(v, max_chars) for k, v in value.items()}
    if isinstance(value, list):
        return [limit_size(v, max_chars) for v in value]
    return value


def sanitize_payload(value: Any, project_settings: dict[str, Any] | None) -> Any:
    """Apply a project's privacy settings to an input or output before storage."""
    settings = (project_settings or {}).get("privacy", {})
    if value is None:
        return None
    if settings.get("capture_payloads", True) is False:
        return {"_not_captured": "Payload capture is switched off for this project"}
    return limit_size(redact(value, settings.get("redaction", {})))
