"""Refuses programs, archives, databases, private configuration and secrets in Git. Runs in CI and before a push.

python3 scripts/check_repository.py            # files that Git tracks
python3 scripts/check_repository.py --history  # also every version of every file ever committed
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

NAMES = re.compile(
    r"\.(exe|msi|dll|dmg|pkg|app|bat|scr|com|jar|zip|tar|t?gz|7z|rar|iso|so|dylib|whl|db|sqlite3?|db-wal|db-shm|pem|key|p12|pfx|keystore|log)$"
    r"|(^|/)(\.env(\.(?!example$)[^/]*)?|\.secret[^/]*|id_(rsa|ed25519|ecdsa)[^/]*|credentials[^/]*\.json|\.npmrc|\.pypirc|\.netrc)$",
    re.I,
)
PROGRAMS = {b"MZ": "Windows program", b"\x7fELF": "Linux program", b"\xcf\xfa\xed\xfe": "macOS program",
            b"\xca\xfe\xba\xbe": "macOS program or Java class", b"PK\x03\x04": "archive", b"\x1f\x8b": "archive",
            b"SQLite format 3": "database"}  # fmt: skip
SECRETS = {
    "OpenAI-style key": r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{40,}",
    "Anthropic key": r"\bsk-ant-[A-Za-z0-9_-]{40,}",
    "Google key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})",
    "AWS key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{20,}",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "Stripe key": r"\b[rs]k_live_[A-Za-z0-9]{20,}",
    "private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----\s+[A-Za-z0-9+/=\s]{100,}",
    "AgentOps secret with a value": r"(?m)^\s*(?:export )?(?:AGENTOPS_SECRET_KEY|POSTGRES_PASSWORD)=[^\s$#]{12,}",
}
# Published examples that every scanner knows. AWS prints this one in its own documentation.
KNOWN_EXAMPLES = {"AKIAIOSFODNN7EXAMPLE"}
LARGEST = 3_000_000


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout  # noqa: S603, S607


def inspect(path: str, data: bytes) -> list[str]:
    found = []
    if NAMES.search(path):
        found.append("this kind of file does not belong in the repository")
    if len(data) > LARGEST:
        found.append(f"{len(data) / 1e6:.1f} MB is too large")
    found += [f"looks like a {kind}" for magic, kind in PROGRAMS.items() if data.startswith(magic)]
    text = data.decode("utf-8", "ignore")
    for kind, pattern in SECRETS.items():
        for match in re.finditer(pattern, text):
            if match[0] not in KNOWN_EXAMPLES:
                line = text.count("\n", 0, match.start()) + 1
                found.append(f"line {line}: {kind} {match[0][:8]}…")  # never print the whole value
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    files = [p for p in git("ls-files", "-z").decode().split("\0") if p]
    checked, problems = 0, []
    for path in files:
        checked += 1
        problems += [f"{path}: {x}" for x in inspect(path, git("show", f":{path}"))]
    if args.history:
        seen = set()
        for line in git("rev-list", "--objects", "--all").decode("utf-8", "replace").splitlines():
            blob, _, path = line.partition(" ")
            if path and blob not in seen and git("cat-file", "-t", blob).strip() == b"blob":
                seen.add(blob)
                checked += 1
                problems += [f"{path} ({blob[:8]}): {x}" for x in inspect(path, git("cat-file", "blob", blob))]
    for problem in sorted(set(problems)):
        print(problem)
    print(f"{checked} files checked, {len(set(problems))} problems")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
