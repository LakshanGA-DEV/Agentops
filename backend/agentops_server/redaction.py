"""Secret and personal-data redaction, applied before anything is stored or logged.

Redaction is pattern based. It reduces accidental capture; it cannot promise that every possible
secret format is recognised. Projects can add their own patterns, or switch payload capture off.
"""

from __future__ import annotations

from typing import Any

import regex

REGEX_TIMEOUT = 0.25

_SENSITIVE_KEY = regex.compile(
    r"^(.*[_\-.])?(password|passwd|passphrase|secret|api[_-]?key|apikey|authorization|auth[_-]?token|access[_-]?token"
    r"|refresh[_-]?token|session[_-]?token|id[_-]?token|private[_-]?key|client[_-]?secret|cookie|set-cookie|token"
    r"|credentials?|pwd|secret[_-]?key|secret[_-]?access[_-]?key)$",
    regex.IGNORECASE,
)

_SECRET_PATTERNS: list[tuple[str, Any]] = [
    (
        "private_key",
        regex.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", regex.DOTALL),
    ),
    ("anthropic_key", regex.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,}")),
    ("openai_key", regex.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}")),
    ("google_key", regex.compile(r"\bAIza[A-Za-z0-9_\-]{30,}")),
    ("github_token", regex.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("aws_key", regex.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("slack_token", regex.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("agentops_key", regex.compile(r"\baok_[A-Za-z0-9_\-]{20,}")),
    ("jwt", regex.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}")),
    ("bearer", regex.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{16,}=*")),
    ("url_password", regex.compile(r"(?<=://[^/\s:@]{1,64}:)[^/\s@]{3,}(?=@)")),
]
_PII_PATTERNS: dict[str, Any] = {
    "email": regex.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    "phone": regex.compile(r"(?<![\w.])\+?\d{1,3}[\s\-]?\(?\d{3,5}\)?[\s\-]?\d{3}[\s\-]?\d{3,4}(?![\w.])"),
}
_CARD = regex.compile(r"\b(?:\d[ \-]?){12,18}\d\b")


def _is_secret_key(key: str) -> bool:
    """Match field names in snake, kebab and camel case: db_password, x-api-key, userPassword."""
    return bool(_SENSITIVE_KEY.match(regex.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)))


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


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
    for name, pattern in _SECRET_PATTERNS:
        text = pattern.sub(f"[REDACTED:{name}]", text)
    if rules.get("cards", True):
        text = _CARD.sub(
            lambda m: "[REDACTED:card]" if _luhn(regex.sub(r"\D", "", m.group())) else m.group(),
            text,
        )
    for name, pattern in _PII_PATTERNS.items():
        if rules.get(name + "s", False):
            text = pattern.sub(f"[REDACTED:{name}]", text)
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
            if isinstance(key, str) and _is_secret_key(key) and item not in (None, "", [], {}):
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
