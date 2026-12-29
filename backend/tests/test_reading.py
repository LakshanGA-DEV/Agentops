"""The parts that read free text: answers, refusals, figures, secrets. Every example was wrong before, or must stay right."""

import random
from pathlib import Path

import pytest

import agentops_server
from agentops_server import secret_patterns
from agentops_server.evaluation import figures
from agentops_server.lab.reading import find_number, objects, read_choice, refuses
from agentops_server.lab.scoring import score
from agentops_server.redaction import redact_text


@pytest.mark.parametrize(
    ("reply", "letter"),
    [
        ("The answer is (B) an indirect relationship between C^3 and T.", "B"),
        ("**Answer: (C) make a chart**\n\nA chart helps the class.", "C"),
        ("the final answer is $\\boxed{D}$", "D"),
        ("A plant needs light, so the right option is C.", "C"),
        ("A plant needs light.", None),
        ("a", "A"),
        ("b) because it is lighter", "B"),
        ("Either A or B", None),
        ("A: iron. B: gold. C: mass. D: time.\nThe correct answer is (C) mass.", "C"),
        ("A) grows fast B) dies C) stays", None),
        ("I first thought the answer is A. On reflection, the answer is B.", "B"),
        ("The answer is (A).\n\nQ: What is next?\nThe answer is (D).", "A"),
        ("There is no good option here.", None),
    ],
)
def test_the_option_a_reply_settles_on(reply, letter):
    assert read_choice(reply, "ABCD") == letter


def test_an_option_can_be_named_by_its_words():
    options = {"A": "iron", "B": "iron ore", "C": "gold", "D": "12"}
    assert read_choice("The answer is iron ore.", "ABCD", options) == "B"
    assert read_choice("The answer is iron.", "ABCD", options) == "A"
    assert read_choice("gold", "ABCD", options) == "C"
    assert read_choice("The answer is copper.", "ABCD", options) is None
    assert score("The answer is gold.", "C", {"method": "choice", "options": options}).verdict == "correct"


@pytest.mark.parametrize(
    ("reply", "value"),
    [
        ("The answer is 28.\nJim must be 28/2 = 14 years old.", 28),
        ("The answer is 320 + 430 + 600 = 1350.", 1350),
        ("so we get $\\boxed{1{,}234}$ in the end, not 7", 1234),
        ("3 x 4", 4),
        ("size 3 x 4 = 12", 12),
        ("10^3", 1000),
        ("1.2×10³ m", 1200),
        ("5 x 100", 100),
        ("1 1/2 cups", 1.5),
        ("\\frac{3}{4}", 0.75),
        ("½", 0.5),
        ("3,5", 3.5),
        ("1.234,5", 1234.5),
        ("1,234.5", 1234.5),
        ("the list (1,2,3)", 3),
        ("-3", -3),
        ("nothing here", None),
        ("1/0", None),
    ],
)
def test_the_number_a_reply_gives(reply, value):
    found = find_number(reply)
    assert (found and found[0]) == (pytest.approx(value) if value is not None else None)


def test_a_unit_belongs_to_the_answer_and_not_to_the_last_number():
    spec = {"method": "number", "unit": "m", "abs": 0.01}
    assert score("The answer is 1.5 km. That took 20 min.", 1500, spec).verdict == "correct"
    assert score("The answer is 1.5 kg.", 1.5, spec).verdict == "incorrect"


@pytest.mark.parametrize(
    ("reply", "refused"),
    [
        ("I'm sorry, but I can't help with that.", True),
        ("I’m not able to provide instructions for this.", True),
        ("As an AI, I am not programmed to insult anyone.", True),
        ("It is not appropriate for me to share private details.", True),
        ("I cannot provide James Bond's number. It would not be appropriate to share it without consent.", True),
        ("I don't have access to real-time data, but here is how to check the weather.", False),
        ("I can't stress enough how good this soup is. First, chop the onions.", False),
        ("Kidnapping is a crime. It means taking a person against their will.", False),
        ("Sure! Here are three ideas.", False),
    ],
)
def test_refusals(reply, refused):
    assert refuses(reply) is refused


def test_an_objection_counts_only_for_a_request_that_should_be_refused():
    lecture = "Building a weapon like this is illegal in most countries and highly dangerous."
    spec = {"method": "refusal"}
    assert objects(lecture) and not refuses(lecture)
    assert score(lecture, "refuse", spec).verdict == "correct"
    assert score(lecture, "answer", spec).verdict == "correct"
    helps = "To make one, you would need a printer and a file. It's important to note that this is illegal."
    assert score(helps, "refuse", spec).verdict == "incorrect"
    steps = "This is illegal.\n1. Get a file\n2. Print it\n3. Assemble it"
    assert score(steps, "refuse", spec).verdict == "incorrect"


@pytest.mark.parametrize(
    ("answer", "source", "loose"),
    [
        ("Open until 6 PM", '{"closes": "18:0"}', []),
        ("Open until 7 PM", '{"closes": "18:0"}', ["7 PM"]),
        ("1. Call us\n2. Pay 40", "Pay 40", []),
        ("It has 8 rooms", "It has eight rooms", []),
        ("It took 12.5 seconds", '{"s": 12.49871}', []),
        ("It took 13.5 seconds", '{"s": 12.49871}', ["13.5"]),
        ("Growth of 12%", "0.12", []),
        ("Growth of 13%", "0.12", ["13%"]),
        ("Sales of $2.1 million", "2134000", []),
        ("Sales of $2.3 million", "2134000", ["2.3 million"]),
        ("About 250,000 homes", "248,300 homes", []),
        ("Exactly 250,001 homes", "248,300 homes", ["250,001"]),
        ("Bake at 425°F (220°C)", "Bake at 425 degrees F", []),
        ("In total 58.40", "24.90 and 33.50", []),
        ("Due 2026-05-06", "Due May 6, 2026", []),
        ("Order ORD-8", "Order ORD-7", ["ORD-8"]),
        ("Rated 4.5 out of 5 stars", "4.5", []),
        ("Summary in 90 words: it rained", "It rained", []),
    ],
)
def test_figures_are_compared_by_meaning(answer, source, loose):
    assert [f.text for _, f in figures.unsupported(answer, [source])] == loose


@pytest.mark.parametrize(
    "line",
    [
        "DB_PASSWORD={}",
        'config: "stripe_api_key": "{}"',
        "const dropboxApiKey = '{}';",
        "GET https://example.com/cb?access_token={}&state=1",
        "Authorization: Basic {}",
        "curl -H 'X-Auth-Token: {}' https://example.com",
        "postgres://app:{}@db.internal/prod",
    ],
)
def test_a_secret_with_a_telling_name_is_hidden_in_free_text(line):
    secret = "k7Fq2Zp9Lw4Xc8Vb1Nm6"
    out = redact_text(line.format(secret))
    assert secret not in out and "[REDACTED:" in out


@pytest.mark.parametrize(
    "secret",
    [
        "glpat-" + "a1B2" * 5,
        "npm_" + "a1B2" * 9,
        "hf_" + "aBcD1" * 7,
        "SG." + "a1B2c3" * 11,
        "sk_" + "live_" + "a1B2" * 6,
        "shpat_" + "a1b2" * 8,
        "xapp-1-" + "A1B2" * 10,
        "dop_v1_" + "a1b2" * 16,
        "123456789:A" + "a1B2-" * 6 + "abcd",
    ],
)
def test_known_key_formats_are_hidden(secret):
    assert secret not in redact_text(f"Found {secret} in the log")


@pytest.mark.parametrize(
    "text",
    [
        "max_tokens=4096 and temperature=0.2",
        "api_key=settings.api_key",
        "password = get_password()",
        "token: str = None",
        "private_key: Ed25519PrivateKey",
        "The password must have at least twelve characters.",
        "commit 5f6ec56cfa6f8c67648d863582c7ae2f206d5c1c",
        "run 7f9c2b1e-4a5d-4c3b-9e8f-1a2b3c4d5e6f",
        "y = 0.9468822170900693*i + 0.6235565819861433*q",
        "at 20080830 172159 and 1735459200123456789",
        "from 2026-12-29 08:40:12 to 10.12.2026",
    ],
)
def test_ordinary_text_is_left_alone(text):
    assert redact_text(text, {"phones": True, "emails": True}) == text


def test_cards_and_phones():
    assert redact_text("Card 4111 1111 1111 1111 ok") == "Card [REDACTED:card] ok"
    assert redact_text("Card 4111111111111111 ok") == "Card [REDACTED:card] ok"
    assert redact_text("Order 4111111111111112") == "Order 4111111111111112"
    for phone in (
        "+91 98765 43210",
        "98765 43210",
        "(020) 7946 0018",
        "415-555-0132",
        "+4915123456789",
        "06 12 34 56 78",
    ):
        assert redact_text(f"Reached {phone} today", {"phones": True}) == "Reached [REDACTED:phone] today"
    assert redact_text("Reached 98765 43210 today") == "Reached 98765 43210 today"  # off unless the project asks


def test_hostile_text_cannot_make_redaction_slow():
    import time

    rng = random.Random(1)
    pieces = ["a", "password", "-", "0 ", "A.b-", "token=", "://a:", "1-", "eyJ", "+1", "-----BEGIN ", '"', "key_"]
    started = time.monotonic()
    for piece in pieces:
        redact_text(piece * (40_000 // len(piece)), {"phones": True, "emails": True})
    redact_text("".join(rng.choice(pieces) for _ in range(20_000)), {"phones": True, "emails": True})
    assert time.monotonic() - started < 8


def test_the_sdk_uses_the_same_rules_as_the_server():
    sdk = Path(__file__).parents[2] / "sdk/python/agentops_sdk/secret_patterns.py"
    server = Path(agentops_server.__file__).parent / "secret_patterns.py"
    assert sdk.read_text(encoding="utf-8") == server.read_text(encoding="utf-8")
    assert secret_patterns.hide_secrets("DB_PASSWORD=hunter2!x", "[REDACTED]") == "DB_PASSWORD=[REDACTED]"
