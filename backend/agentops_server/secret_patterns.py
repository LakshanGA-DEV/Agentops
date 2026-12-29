"""Recognising secrets in free text. The server and the SDK use the same file; a test keeps the two copies equal.

Two ideas, because no list of formats is ever complete:
1. Formats that identify themselves, such as "ghp_" for GitHub or "xoxb-" for Slack.
2. Any value that is assigned to a telling name: DB_PASSWORD=..., "api_key": "...", ?access_token=...
Coverage and false alarms are measured by scripts/measure_accuracy.py.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_END = r"(?![A-Za-z0-9_\-])"
# Prefixes that issuers chose so that leaked keys can be found. The number is the shortest accepted rest.
_PREFIXES: dict[str, tuple[str, int]] = {
    "anthropic_key": (r"sk-ant-", 16),
    "openai_key": (r"sk-(?:proj-|svcacct-|admin-)?", 20),
    "google_key": (r"AIza|ya29\.|GOCSPX-", 24),
    "github_token": (r"gh[pousr]_|github_pat_", 30),
    "gitlab_token": (
        r"gl(?:pat|cbt|dt|ft|imt|agent|ffct|oas|ptt|rt|rtr|soat|wt)-|GR1348941|_gitlab_session=|glcbt-", 20,
    ),
    "slack_token": (r"xox[a-z](?:\.xox[a-z])?-|xapp-\d-|xoxe-\d-", 10),
    "stripe_key": (r"(?:sk|rk)_(?:test|live|prod)_|whsec_", 10),
    "huggingface_token": (r"hf_|api_org_", 30),
    "npm_token": (r"npm_", 30),
    "pypi_token": (r"pypi-", 40),
    "rubygems_key": (r"rubygems_", 40),
    "agentops_key": (r"aok_", 20),
    "digitalocean_token": (r"do[opr]_v1_", 40),
    "databricks_token": (r"dapi", 32),
    "shopify_token": (r"shp(?:at|ca|pa|ss)_", 32),
    "sendgrid_key": (r"SG\.", 40),
    "sendinblue_key": (r"xkeysib-", 40),
    "twilio_key": (r"(?:SK|AC)(?=[0-9a-fA-F]{32}(?![0-9A-Za-z]))", 32),
    "mailgun_key": (r"(?:key|pubkey)-(?=[0-9a-fA-F]{32}(?![0-9A-Za-z]))", 32),
    "postman_key": (r"PMAK-", 40),
    "notion_token": (r"ntn_|secret_(?=[A-Za-z0-9]{43}(?![A-Za-z0-9]))", 40),
    "linear_key": (r"lin_(?:api|oauth)_", 30),
    "airtable_token": (r"pat(?=[A-Za-z0-9]{14}\.)", 50),
    "grafana_token": (r"glc_|glsa_|eyJrIjoi", 30),
    "hashicorp_token": (r"hv[sbr]\.|(?<=[A-Za-z0-9]{14}\.)atlasv1\.", 20),
    "docker_token": (r"dckr_(?:pat|oat)_", 20),
    "pulumi_token": (r"pul-", 40),
    "planetscale_token": (r"pscale_(?:tkn|oauth|pw)_", 30),
    "doppler_token": (r"dp\.(?:pt|st|ct|scim|audit)\.", 40),
    "fly_token": (r"fo1_|fm[12][ar]?_", 40),
    "sentry_token": (r"sntry[su]_", 40),
    "square_token": (r"EAAA|sq0(?:atp|csp)-", 22),
    "facebook_token": (r"EAA[MC]", 80),
    "perplexity_key": (r"pplx-", 40),
    "groq_key": (r"gsk_", 40),
    "replicate_token": (r"r8_", 36),
    "newrelic_key": (r"NRAK-|NRJS-|NRII-", 18),
    "easypost_key": (r"EZ[AT]K", 50),
    "shippo_token": (r"shippo_(?:live|test)_", 40),
    "flutterwave_key": (r"FLW(?:PUBK|SECK)_TEST-|FLWSECK_TEST", 12),
    "octopus_key": (r"API-(?=[A-Z0-9]{26}(?![A-Za-z0-9]))", 26),
    "harness_key": (r"(?:pat|sat)\.(?=[\w-]{22}\.[0-9a-f]{24}\.)", 50),
    "dynatrace_token": (r"dt0c01\.", 40),
    "duffel_token": (r"duffel_(?:test|live)_", 40),
    "frameio_token": (r"fio-u-", 40),
    "infracost_key": (r"ico-", 32),
    "intra42_secret": (r"s-s4t2(?:ud|af)-", 40),
    "prefect_token": (r"pnu_", 36),
    "readme_token": (r"rdme_", 60),
    "scalingo_token": (r"tk-us-", 40),
    "settlemint_token": (r"sm_(?:aat|pat|sat)_", 16),
    "clojars_token": (r"CLOJARS_", 50),
    "heroku_key": (r"HRKU-AA", 50),
    "sourcegraph_token": (r"sgp_", 40),
    "clickhouse_key": (r"4b1d", 38),
    "adobe_secret": (r"p8e-", 32),
    "artifactory_token": (r"AKCp|cmVmd", 50),
    "authress_key": (r"(?:sc|ext|scauth|authress)_(?=[a-z0-9]{5,30}\.)", 60),
    "cloudflare_key": (r"v1\.0-", 100),
    "freemius_key": (r"sk_(?=[\S]{29}(?!\S))", 29),
    "openshift_token": (r"sha256~", 43),
    "aws_bedrock_key": (r"ABSK(?=.{60})|bedrock-api-key-", 20),
}  # fmt: skip
_BODY = r"[A-Za-z0-9_\-+/=.~]"

_SPECIAL: list[tuple[str, str]] = [
    ("private_key",
     r"-----BEGIN[ A-Z0-9_-]{0,100}PRIVATE KEY(?: BLOCK)?-----[\s\S]*?"
     r"(?:-----END[ A-Z0-9_-]{0,100}PRIVATE KEY(?: BLOCK)?-----|\Z)"),
    ("aws_key", r"\b(?:AKIA|ASIA|ABIA|ACCA|A3T[A-Z0-9])[A-Z0-9]{16}\b"),
    ("alibaba_key", r"\bLTAI[A-Za-z0-9]{12,30}\b"),
    ("jwt", r"\bey[A-Za-z0-9]{15,}\.ey[A-Za-z0-9/_\\-]{15,}\.(?:[A-Za-z0-9/_\\-]{10,}={0,2})?"),
    ("jwt", r"\bZXlK[A-Za-z0-9+/=]{60,}"),
    ("onepassword_key", r"\bA3-[A-Z0-9]{6}-(?:[A-Z0-9]{11}|[A-Z0-9]{6}-[A-Z0-9]{5})(?:-[A-Z0-9]{5}){3}\b"),
    ("age_key", r"\bAGE-SECRET-KEY-1[0-9A-Z]{58}\b"),
    ("azure_secret", r"(?<![\w~.-])[A-Za-z0-9_~.]{3}\dQ~[A-Za-z0-9_~.-]{31,34}(?![\w~-])"),
    ("telegram_token", r"\b\d{8,10}:A[A-Za-z0-9_-]{34}(?![\w-])"),
    ("discord_token", r"\b[MNO][A-Za-z\d_-]{23,27}\.[\w-]{6}\.[\w-]{27,40}"),
    ("vault_token", r"(?<![\w.])s\.[A-Za-z0-9]{24}(?![\w.])"),
    ("facebook_app_token", r"\b\d{15,16}(?:\||%7C)[0-9A-Za-z_\-]{27,40}\b"),
    ("terraform_token", r"\b[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_=-]{60,70}"),
    ("maxmind_key", r"\b[A-Za-z0-9]{6}_[A-Za-z0-9]{29}_mmk\b"),
    ("webhook_url",
     r"https://(?:hooks\.slack\.com/(?:services|workflows|triggers)/|discord(?:app)?\.com/api/webhooks/)[\w+/-]{20,}"),
    ("sensitive_url", r"(?<=://)[a-f0-9]{8}:[a-f0-9]{8}(?=@)"),
    ("bearer", r"(?i:\bbearer\s+|\b(?:basic|token)\s+(?=[A-Za-z0-9._~+/=-]*\d))[A-Za-z0-9._~+/\-]{16,}=*"),
    ("curl_user",
     r"(?:(?<=\s-u\s)|(?<=\s--user\s)|(?<=\s-u)|(?<=\s--user=))[\"']?[^\s\"':$]{1,80}:[^\s\"'$]{3,}[\"']?"),
    ("url_password",
     r"(?<=://)([^/\s:@<>\[\]{}\"']{0,64}):(?!password@|passwd@|pass@)[^/\s@<>\[\]{}\"']{3,200}(?=@[\w\[])"),
]  # fmt: skip

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [(name, re.compile(rule)) for name, rule in _SPECIAL] + [
    (name, re.compile(rf"(?<![A-Za-z0-9_])(?:{prefix}){_BODY}{{{rest},}}"))
    for name, (prefix, rest) in _PREFIXES.items()
]

SENSITIVE_KEY = re.compile(
    r"^(.*[_\-.])?(password|passwd|passphrase|secret|api[_-]?key|apikey|authorization|auth[_-]?token|access[_-]?token"
    r"|refresh[_-]?token|session[_-]?token|id[_-]?token|private[_-]?key|client[_-]?secret|cookie|set-cookie|token"
    r"|credentials?|pwd|secret[_-]?key|secret[_-]?access[_-]?key|access[_-]?key|signing[_-]?key|encryption[_-]?key)$",
    re.IGNORECASE,
)

_NAMED = re.compile(
    r"(?<![A-Za-z0-9])(?P<name>[A-Za-z0-9_.\-]{0,60}?(?P<word>password|passwd|passphrase|pwd|secret|api[_-]?key|token"
    r"|credentials?|(?:access|private|signing|encryption|auth|account|license)[_-]?key|client[_-]?(?:id|secret))"
    r"(?:[_-](?:id|key|value|hash|base64|b64|prod|dev|test|live|v?\d))?)(?P<mid>\\?[\"']?\s{0,3}(?::=|=>|=|:)\s{0,3}"
    r"(?P<quote>\\?[\"'`]?))(?P<value>[^\s\"'`,;<>(){}\[\]\\&]{6,4096})(?P<after>.?)",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(
    r"^(?:\$|%|<|\*{3}|x{4,}$|\.{3}|your|my[_-]|example|sample|dummy|placeholder|changeme|redacted|\[?redacted|none$|null$"
    r"|true$|false$|undefined$|process\.env|os\.environ|env\.|settings\.|config\.|self\.|secrets\.|vars\.|string$|str$"
    r"|required|optional|https?://)",
    re.IGNORECASE,
)


def is_secret_name(name: str) -> bool:
    """Match field names in snake, kebab and camel case: db_password, x-api-key, userPassword."""
    return bool(SENSITIVE_KEY.match(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)))


def _varied(value: str) -> bool:
    """True when the characters are as mixed as in a generated key, unlike a word or an identifier."""
    counts = Counter(value)
    bits = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    return bits >= min(3.0, 0.72 * math.log2(len(value)))


def _is_value(match: re.Match[str]) -> bool:
    value, quoted = match["value"].rstrip(".:"), bool(match["quote"])
    if len(value) < 6 or _PLACEHOLDER.match(value) or match["after"] == "(":
        return False
    letters, digits = any(c.isalpha() for c in value), any(c.isdigit() for c in value)
    if match["word"].casefold() in {"password", "passwd", "passphrase", "pwd"}:
        tight = "=" in match["mid"] and " " not in match["mid"]  # DB_PASSWORD=value, as in an environment file
        plain_name = value.replace("_", "").replace(".", "").isalpha()
        if quoted:
            return " " not in value
        return not plain_name or (tight and match["after"] not in {",", ")", "."} and match["name"].isupper())
    if len(value) < 12 or not letters:
        return False
    if re.search(r"(?:Key|Keys|Token|Types?|Secret|Password)$", value):
        return False  # the name of a type or a setting, not a value
    if digits:
        return _varied(value)
    # Letters only: a long mixture of cases is a key, an identifier such as getAccessToken is not.
    return len(value) >= 24 and _varied(value) and not re.search(r"[_.]", value) and (quoted or value.islower())


# In ordinary text the long runs of key characters are words, so most patterns never have to run.
_RUN = re.compile(rf"{_BODY}{{15,}}")
_PLAIN_WORDS = re.compile(r"[A-Za-z]?[a-z]+(?:[\-/.][A-Za-z]?[a-z]+)*[.\-=/~+]*")
_NEEDS: dict[str, tuple[str, ...]] = {
    "private_key": ("PRIVATE KEY",),
    "curl_user": (" -u", " --user"),
    "url_password": ("://",),
    "sensitive_url": ("://",),
    "webhook_url": ("https://hooks.", "https://discord"),
    "bearer": ("earer ", "EARER ", "asic ", "ASIC ", "oken ", "OKEN "),
}
_WORDS = ("pass", "pwd", "secret", "key", "token", "credential", "client")


def hide_secrets(text: str, label: str = "[REDACTED:{}]") -> str:
    """Replace every recognised secret. Names and surrounding text stay, so the result is still readable."""
    if len(text) < 8:
        return text
    long_runs = any(not _PLAIN_WORDS.fullmatch(run) for run in _RUN.findall(text))
    for name, pattern in SECRET_PATTERNS:
        needs = _NEEDS.get(name)
        if not (any(n in text for n in needs) if needs else long_runs):
            continue
        shown = label.format(name)
        if name == "url_password":
            text = pattern.sub(lambda m, shown=shown: f"{m[1]}:{shown}", text)  # type: ignore[misc]
        else:
            text = pattern.sub(lambda m, shown=shown: shown, text)  # type: ignore[misc]

    if not ("=" in text or ":" in text):
        return text
    lowered = text.casefold()
    if not any(w in lowered for w in _WORDS):
        return text

    def named(match: re.Match[str]) -> str:
        if not _is_value(match):
            return match[0]
        return f"{match['name']}{match['mid']}{label.format('value')}{match['after']}"

    return _NAMED.sub(named, text)


# ---------------------------------------------------------------- cards and phone numbers

_CARD = re.compile(r"(?<![\w.])(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}|\d{4}([ -])\d{6}\2\d{4,5})(?!\w|[.-]\d)")
_ISSUER = re.compile(r"4|5[1-5]|2[2-7]|3[47]|3[0689]|35|6(?:011|4|5|2)")
_PHONE = re.compile(
    r"(?<![\w+./-])(?:"
    r"(?:\+|00)[1-9]\d{0,2}(?:[ ().\-/]{0,2}\d){5,13}"  # international: +91 98765 43210
    r"|\(\d{2,5}\)[ .-]?\d{2,5}(?:[ .-]?\d{2,5}){1,3}"  # (020) 7946 0018
    r"|0\d{1,4}(?:[ .-]\d{2,5}){1,4}"  # 020 7946 0018, 06 12 34 56 78
    r"|(?:1[ .-])?\d{3}[ .-]\d{3}[ .-]\d{4}"  # 415-555-0132
    r"|[6-9]\d{4}[ -]\d{5}"  # 98765 43210
    r")(?![\w/]|[.-]\d)"
)
_NAMED_PHONE = re.compile(
    r"(\b(?:phone|mobile|tel|telephone|whatsapp|cell)(?: (?:number|no\.?))?\W{1,4})(\d[\d ().-]{5,16}\d)\b",
    re.IGNORECASE,
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def hide_cards(text: str, label: str = "[REDACTED:card]") -> str:
    def replace(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match[0])
        return label if _ISSUER.match(digits) and 13 <= len(digits) <= 19 and _luhn(digits) else match[0]

    return _CARD.sub(replace, text)


def hide_phones(text: str, label: str = "[REDACTED:phone]") -> str:
    def replace(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match[0])
        date = re.fullmatch(r"0?\d{1,2}[ .-]\d{1,2}[ .-]\d{4}", match[0])
        return match[0] if date or not 7 <= len(digits) <= 15 else label

    return _PHONE.sub(replace, _NAMED_PHONE.sub(lambda m: m[1] + label, text))
