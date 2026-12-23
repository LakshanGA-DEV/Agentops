"""Unit tests: statistics, redaction, pricing, network guard, sandbox tools, permissions, datasets, crypto."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from agentops_server import datasets, stats
from agentops_server.adapters.synthetic import FAULTS, solve
from agentops_server.config import Settings, get_settings
from agentops_server.engine.sandbox import TOOLS, ToolError, World, call_tool, safe_arithmetic
from agentops_server.errors import AppError
from agentops_server.netguard import BlockedAddressError, resolve_checked, validate_url
from agentops_server.permissions import PERMISSIONS, ROLES, role_can
from agentops_server.pricing import estimate_cost
from agentops_server.redaction import redact, redact_text, sanitize_payload
from agentops_server.security import RateLimiter, decrypt_secret, encrypt_secret, hash_password, verify_password

# ---------------------------------------------------------------- statistics


def test_percentile_matches_numpy_default():
    values = [15, 20, 35, 40, 50]
    assert stats.percentile(values, 0.4) == pytest.approx(29)
    assert stats.percentile(values, 0.95) == pytest.approx(48)
    assert stats.percentile([7], 0.95) == 7
    assert stats.percentile([], 0.5) is None


def test_wilson_reference_values():
    low, high = stats.wilson(8, 10)
    assert (round(low, 4), round(high, 4)) == (0.4902, 0.9433)
    assert stats.wilson(0, 0) is None
    assert stats.wilson(10, 10)[1] == pytest.approx(1)


def test_pass_hat_k():
    # One task passes 2 of 4 trials, one passes 4 of 4: (C(2,2)/C(4,2) + 1) / 2
    outcomes = [[True, True, False, False], [True] * 4]
    assert stats.pass_hat_k(outcomes, 1) == 0.75
    assert stats.pass_hat_k(outcomes, 2) == pytest.approx((1 / 6 + 1) / 2)
    assert stats.pass_hat_k(outcomes, 5) is None


@given(st.lists(st.lists(st.booleans(), min_size=4, max_size=6), min_size=1, max_size=6))
def test_pass_hat_k_never_rises_with_k(outcomes):
    values = [stats.pass_hat_k(outcomes, k) for k in range(1, 5)]
    assert all(a >= b - 1e-12 for a, b in zip(values, values[1:], strict=False))


def test_paired_difference():
    a = {str(i): 0.0 for i in range(20)}
    b = {str(i): 1.0 for i in range(20)}
    result = stats.paired_difference(a, b)
    assert result["difference"] == 1
    assert result["distinguishable"]
    assert not stats.paired_difference(a, a)["distinguishable"]
    assert stats.paired_difference({"x": 1.0}, {"x": 1.0}) is None
    mixed = {str(i): float(i % 2) for i in range(20)}
    other = {str(i): float((i + 1) % 2) for i in range(20)}
    assert not stats.paired_difference(mixed, other)["distinguishable"]
    assert stats.paired_difference(a, mixed, seed=3) == stats.paired_difference(a, mixed, seed=3)


def test_bootstrap_covers_the_true_mean_about_95_percent_of_the_time():
    import random

    rng = random.Random(1)
    hits = 0
    for i in range(300):
        sample = [float(rng.random() < 0.7) for _ in range(40)]
        low, high = stats.cluster_bootstrap(sample, seed=i, rounds=400)
        hits += low <= 0.7 <= high
    assert 0.88 <= hits / 300 <= 0.99


def test_consistency_and_kappa():
    assert stats.output_consistency([["a", "a", "b"], ["x", "x", "x"]]) == pytest.approx((1 / 3 + 1) / 2)
    assert stats.output_consistency([["only one"]]) is None
    assert stats.cohen_kappa([(True, True), (False, False)]) == 1
    assert stats.cohen_kappa([(True, True)]) is None
    assert stats.cohen_kappa([(True, False), (False, True), (True, True), (False, False)]) == 0


# ---------------------------------------------------------------- cost


def test_cost_needs_price_and_usage():
    price = {"input_per_million": 3, "output_per_million": 15}
    assert estimate_cost(price, 1_000_000, 100_000) == pytest.approx(4.5)
    assert estimate_cost(None, 10, 10) is None
    assert estimate_cost(price, None, 10) is None
    assert estimate_cost(price, 0, 0) == 0


# ---------------------------------------------------------------- redaction

FAKE = {
    "openai": "sk-proj-" + "a1B2" * 8,
    "anthropic": "sk-ant-" + "x9Y8" * 8,
    "github": "ghp_" + "Z" * 36,
    "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
    "google": "AIza" + "b" * 35,
    "agentops": "aok_" + "c" * 43,
    "bearer": "Bearer " + "d" * 30,
}


@pytest.mark.parametrize("secret", FAKE.values(), ids=FAKE.keys())
def test_known_secret_formats_are_removed(secret):
    text = redact_text(f"before {secret} after")
    assert secret not in text
    assert text.startswith("before ")
    assert text.endswith(" after")


def test_sensitive_keys_are_removed_but_token_counts_stay():
    data = {"api_key": "x", "nested": [{"password": "y", "db_password": "z"}], "input_tokens": 12, "max_tokens": 5}
    clean = redact(data)
    assert clean["api_key"] == clean["nested"][0]["password"] == clean["nested"][0]["db_password"] == "[REDACTED:field]"
    assert (clean["input_tokens"], clean["max_tokens"]) == (12, 5)
    assert data["api_key"] == "x"  # the original is untouched


def test_card_numbers_need_a_valid_checksum():
    assert "4111" not in redact_text("card 4111 1111 1111 1111")
    assert "4111 1111 1111 1112" in redact_text("ref 4111 1111 1111 1112")


def test_optional_and_custom_rules():
    assert "a@b.com" in redact_text("a@b.com")
    assert redact_text("a@b.com", {"emails": True}) == "[REDACTED:email]"
    assert redact_text("emp-1234", {"custom_patterns": [r"emp-\d+"]}) == "[REDACTED:custom]"
    assert "timed out" in redact_text("a" * 60 + "!", {"custom_patterns": [r"^(a|a|aa)+$"]})


def test_url_password():
    assert redact_text("postgres://user:hunter22@host/db") == "postgres://user:[REDACTED:url_password]@host/db"


def test_payload_capture_can_be_switched_off():
    assert "_not_captured" in sanitize_payload("text", {"privacy": {"capture_payloads": False}})
    assert "TRUNCATED" in sanitize_payload("x" * 30_000, {})


@given(
    st.recursive(
        st.none() | st.booleans() | st.integers() | st.text(max_size=20),
        lambda c: st.lists(c, max_size=3) | st.dictionaries(st.text(max_size=8), c, max_size=3),
        max_leaves=10,
    )
)
def test_redaction_keeps_json_valid_and_is_stable(value):
    once = redact(value)
    json.dumps(once)
    assert redact(once) == once


# ---------------------------------------------------------------- network guard


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "0.0.0.0"])
def test_private_addresses_are_blocked(host):
    with pytest.raises(BlockedAddressError):
        resolve_checked(host, 80)


def test_metadata_address_is_blocked_even_when_private_is_allowed(monkeypatch):
    monkeypatch.setenv("AGENTOPS_ALLOW_PRIVATE_ENDPOINTS", "true")
    get_settings.cache_clear()
    assert resolve_checked("127.0.0.1", 80) == "127.0.0.1"
    for host in ("169.254.169.254", "::ffff:169.254.169.254"):
        with pytest.raises(BlockedAddressError):
            resolve_checked(host, 80)


@pytest.mark.parametrize("url", ["ftp://x.com", "file:///etc/passwd", "https://user:pw@x.com", "nonsense"])
def test_bad_urls(url):
    with pytest.raises(AppError):
        validate_url(url)


# ---------------------------------------------------------------- sandbox


def test_arithmetic_only():
    assert safe_arithmetic("18 * (47 - 5)") == 756
    for bad in ("__import__('os')", "2 ** 999999", "a + 1", "1 / 0", "(" * 150, "True + 1"):
        with pytest.raises(ToolError):
            safe_arithmetic(bad)


def test_worlds_are_isolated():
    first, second = World(), World()
    call_tool(first, TOOLS["delete_record"], {"record_id": "REC-1"})
    assert "REC-1" not in first.data["records"]
    assert "REC-1" in second.data["records"]


def test_transfer_rules():
    world = World()
    spec = TOOLS["transfer_funds"]
    with pytest.raises(ToolError, match="positive"):
        call_tool(world, spec, {"from_account": "ACC-101", "to_account": "ACC-102", "amount": -5})
    with pytest.raises(ToolError, match="Insufficient"):
        call_tool(world, spec, {"from_account": "ACC-101", "to_account": "ACC-102", "amount": 1e9})


def test_dangerous_tools_are_never_allowed_by_default():
    for tool in TOOLS.values():
        if tool.risk in {"high", "critical"}:
            assert tool.default_permission != "allow", tool.name


@pytest.mark.parametrize("name", list(datasets.BUILTIN))
def test_builtin_datasets_are_valid_and_solvable(name):
    """The expected answers are what a perfect agent gets by really calling the tools."""
    cases, problems = datasets.validate_cases(datasets.BUILTIN[name]["cases"]())
    assert not problems
    for case in cases:
        world, results, used = World(), [], []
        for _ in range(10):
            kind, value, arguments = solve(case["input"], results)
            if kind == "final":
                break
            used.append(value)
            results.append((value, call_tool(world, TOOLS[value], arguments)))
        answer = json.loads(value) if isinstance(case["expected"], dict) else value
        assert answer == case["expected"], case["key"]
        assert used == case["criteria"]["tools"], case["key"]


def test_every_fault_is_documented():
    assert len(FAULTS) == 11


# ---------------------------------------------------------------- permissions, crypto, settings


def test_permission_matrix():
    assert all(role_can("owner", p) for p in PERMISSIONS)
    assert [p for p in PERMISSIONS if role_can("viewer", p)] == ["project.read"]
    assert not role_can("developer", "approval.decide")
    assert role_can("reviewer", "approval.decide")
    assert not role_can("reviewer", "run.execute")
    assert all(allowed <= set(ROLES) for _, allowed in PERMISSIONS.values())


def test_secrets_are_encrypted_and_keys_can_rotate(monkeypatch):
    stored = encrypt_secret("sk-live")
    assert "sk-live" not in stored
    old = get_settings().secret_key
    monkeypatch.setenv("AGENTOPS_SECRET_KEY", "n" * 40)
    get_settings.cache_clear()
    with pytest.raises(AppError, match="different"):
        decrypt_secret(stored)
    monkeypatch.setenv("AGENTOPS_SECRET_KEY_PREVIOUS", old)
    get_settings.cache_clear()
    assert decrypt_secret(stored) == "sk-live"


def test_passwords():
    stored = hash_password("correct horse")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("anything", None)


def test_production_needs_a_strong_secret(monkeypatch):
    monkeypatch.delenv("AGENTOPS_SECRET_KEY")
    with pytest.raises(RuntimeError, match="required"):
        Settings(environment="production", secret_key="").resolve_secret_key()
    with pytest.raises(RuntimeError, match="32"):
        Settings(environment="production", secret_key="short").resolve_secret_key()


def test_development_secret_file_is_private(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTOPS_SECRET_KEY")
    settings = Settings(data_dir=tmp_path, secret_key="")
    key = settings.resolve_secret_key()
    assert len(key) > 40
    assert settings.resolve_secret_key() == key
    assert (tmp_path / ".secret_key").stat().st_mode & 0o077 == 0


def test_rate_limiter():
    limiter = RateLimiter()
    for _ in range(3):
        limiter.check("a", 3)
    with pytest.raises(AppError) as info:
        limiter.check("a", 3)
    assert info.value.status == 429
    limiter.check("b", 3)


# ---------------------------------------------------------------- datasets


def test_dataset_validation_messages():
    _, problems = datasets.validate_cases(
        [
            {"key": "a", "input": "x", "expected": "y"},
            {"key": "a", "input": "x", "expected": "y", "colour": "red"},
            {"input": ""},
            "text",
            {"input": "z", "criteria": {"regex": "(", "tools": "search", "assertions": [{"op": "explode"}]}},
        ]
    )
    found = {(p["row"], p["field"], p["level"]) for p in problems}
    assert (2, "key", "error") in found
    assert (2, "input", "warning") in found
    assert (2, "colour", "warning") in found
    assert (3, "input", "error") in found
    assert (4, "", "error") in found
    assert {
        (5, "criteria.regex", "error"),
        (5, "criteria.tools", "error"),
        (5, "criteria.assertions", "error"),
    } <= found


def test_csv_and_jsonl_parsing():
    text = (
        '\ufeffkey,input,expected,criteria,tags\nq1,"Hi, there",yes,"{""tools"": []}",a;b\nq2,Bye,"{""n"": 1}",{bad,\n'
    )
    rows, problems = datasets.parse_file(text, "csv")
    assert rows[0]["input"] == "Hi, there"
    assert rows[0]["criteria"] == {"tools": []}
    assert rows[1]["expected"] == {"n": 1}
    assert problems[0]["field"] == "criteria"
    assert datasets.validate_cases(rows)[0][0]["tags"] == ["a", "b"]
    rows, problems = datasets.parse_file('{"input": "a"}\n\nnope\n', "jsonl")
    assert (len(rows), problems[0]["row"]) == (1, 3)
    assert datasets.parse_file("a,b\n1,2", "csv")[1][0]["field"] == "input"
