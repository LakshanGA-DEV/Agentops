"""Do the figures in an answer appear in what the agent was given?

A figure is a number, a time of day or an ID such as ORD-7. Comparing characters is not enough: "6 PM" and "18:00", "8"
and "eight", "$2.1 million" and "2,100,000", or 12.5 and 12.4987 are the same figure, while the "4." in front of a list
item is not a figure at all. How often this agrees with people is measured by scripts/measure_accuracy.py.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

_ID = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*-\d+(?:-[A-Za-z0-9]+)*\b")
_CLOCK = re.compile(
    r"(?<![\w.:/-])(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?\s?m\b\.?|(?<![\w.:/])(\d{1,2}):(\d{1,2})(?::\d{2})?(?![\w:/])",
    re.IGNORECASE,
)
_NOON = re.compile(r"\b(noon|midday|midnight)\b", re.IGNORECASE)
_NUMBER = re.compile(
    r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?(?!\.\d)"
    r"(?:\s?(%|percent\b|(?:°|degrees\s)\s?[CF]\b|(?:thousand|million|billion|trillion|bn|[kKmMbB])\b))?"
)
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12}
_UNITS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_WORDS: dict[str, float] = {w: i for i, w in enumerate(_UNITS)} | {w: 20 + 10 * i for i, w in enumerate(_TENS)}
_WORDS |= {"dozen": 12, "single": 1, "once": 1, "twice": 2, "couple": 2, "pair": 2, "both": 2, "half": 0.5}
_WORDS |= {
    w: i + 1
    for i, w in enumerate(
        ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]
    )
}
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_MONTH = re.compile(rf"\b({'|'.join(_MONTHS)}|{'|'.join(m[:3] for m in _MONTHS)})\b")
_FEW = 12  # with more numbers than this, almost any figure is a sum of two of them
_SPELLED = re.compile(
    rf"\b({'|'.join(sorted(_WORDS, key=len, reverse=True))})(?:[\s-]({'|'.join(_UNITS[1:10])}))?"
    r"(?:\s(?:and\s)?(hundred|thousand|million|billion))?\b",
    re.IGNORECASE,
)
_ITEM = re.compile(r"(?:^|(?<=[.!?:)\]\n]\s)|(?<=\n))\s*[*_]*(\d{1,2})[.)][*_]*(?=\s+\S)", re.MULTILINE)
# Numbers that talk about the answer itself, or about its sources, and not about the subject.
_ABOUT_ITSELF = re.compile(
    r"\b(?:passages?|sources?|steps?|sections?|options?|documents?|references?|figures?|tables?|parts?|points?|answers?)"
    r"\s*#?\s*\d+(?:\s*(?:,|and|&|-|to)\s*\d+)*"
    r"|\[\d+(?:\s*,\s*\d+)*\]"
    r"|\b(?:in|within|under|with|of|exactly|about|than)\s+\d+\s+(?:words?|sentences?|characters?|bullet)"
    r"|\b\d+[- ]word\b|\(\d+ words\)"
    r"|(?:\bout of|/)\s*(?:a possible )?(?:5|10|100)\b(?:\s*stars?)?"
    r"|\bCOVID-19\b|\b24/7\b|\b24[- ]hours?\b",
    re.IGNORECASE,
)
_ROUGHLY = re.compile(
    r"(?:about|around|approximately|approx\.?|roughly|nearly|almost|over|more than|less than|under|up to|at least"
    r"|some|~|≈|close to|just)\s*[$€£₹]?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Figure:
    text: str
    kind: str  # id | time | number
    value: float | str
    decimals: int = 0
    percent: bool = False
    rough: bool = False
    degrees: str = ""  # C or F
    either_half: bool = False  # a time without AM or PM


@dataclass
class Known:
    """Every figure in the sources, prepared for lookup."""

    ids: set[str] = field(default_factory=set)
    times: set[int] = field(default_factory=set)
    numbers: set[float] = field(default_factory=set)

    def supports(self, f: Figure) -> bool:
        if f.kind == "id":
            return f.value in self.ids
        if f.kind == "time":
            minutes = int(f.value)
            if not self.times:  # an hour may be given as a plain number, such as {"opens": 18}
                return any(minutes == h * 60 for h in self.numbers) or minutes % 60 in self.numbers
            return minutes in self.times or (f.either_half and (minutes + 720) % 1440 in self.times)
        value = float(f.value)
        if value in self.numbers or (f.percent and round(value / 100, 9) in self.numbers):
            return True
        if f.degrees:  # 425 °F next to 220 °C is one temperature, usually rounded to the nearest 5
            other = (value - 32) / 1.8 if f.degrees == "f" else value * 1.8 + 32
            if any(abs(known - other) <= (3 if f.degrees == "f" else 5) for known in self.numbers):
                return True
        slack = 0.5 * 10.0**-f.decimals
        for known in self.numbers:
            # 12.5 for 12.4987, and 12.5% for 0.12498. A whole number in the source is not rounded away.
            if known != int(known) and abs(known - value) <= slack:
                return True
            if f.percent and abs(known * 100 - value) <= slack:
                return True
            # "about 250,000" for 248,300
            if f.rough and value >= 10 and _round_number(value) and abs(known - value) <= 0.1 * abs(known):
                return True
            # 2.1 million for 2,134,000: compared at the precision that was written
            if value >= 1000 and known >= 1000 and abs(known - value) < 0.5 * _last_digit(value):
                return True
        # A total or a difference of two given numbers, as long as there are few enough for that to mean something.
        if len(self.numbers) <= _FEW and value >= 10:
            return any(
                abs(a + b - value) < 1e-6 or abs(abs(a - b) - value) < 1e-6 for a in self.numbers for b in self.numbers
            )
        return False


def _round_number(value: float) -> bool:
    return value == int(value) and len(str(int(value)).rstrip("0")) <= 2


def _last_digit(value: float) -> float:
    """The size of the last written digit: 100,000 for 2,100,000."""
    if value != int(value):
        return 0.0
    digits = str(int(value))
    return float(10 ** (len(digits) - len(digits.rstrip("0")))) if digits.endswith("000") else 0.0


def _markers(text: str) -> list[tuple[int, int]]:
    """Places of the numbers in front of list items. They count up from 1, which tells them from a real figure."""
    spans, wanted = [], 1
    for m in _ITEM.finditer(text):
        number = int(m[1])
        if number == 1 or number == wanted:
            spans.append((m.start(1), m.end(1)))
            wanted = number + 1
    return spans


def _blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """Hide spans without moving anything else, so positions stay valid."""
    out = list(text)
    for start, end in spans:
        out[start:end] = " " * (end - start)
    return "".join(out)


def find(text: str, *, source: bool = False) -> list[tuple[int, Figure]]:
    """Figures with their position. In a source, numbers written as words count as well."""
    found: list[tuple[int, Figure]] = []
    text = _blank(text, _markers(text))
    if not source:
        text = _blank(text, [m.span() for m in _ABOUT_ITSELF.finditer(text)])
    ids = [m for m in _ID.finditer(text) if any(c.isupper() for c in m[0].split("-")[0]) or source]
    found += [(m.start(), Figure(m[0], "id", m[0].casefold())) for m in ids]
    text = _blank(text, [m.span() for m in ids if not source])
    clocks = []
    for m in _CLOCK.finditer(text):
        half = (m[3] or "").casefold()
        hour, minute = int(m[1] or m[4]), int(m[2] or m[5] or 0)
        if hour > 24 or minute > 59:
            continue
        if not 1 <= hour <= 12:
            half = ""  # "20:00 PM" is common and means 20:00
        if half:
            hour = hour % 12 + (12 if half == "p" else 0)
        clocks.append(m)
        minutes = (hour * 60 + minute) % 1440
        found.append((m.start(), Figure(m[0].strip(), "time", minutes, either_half=not half and 1 <= hour <= 12)))
    for m in _NOON.finditer(text):
        found.append((m.start(), Figure(m[0], "time", 0 if m[0].casefold() == "midnight" else 720)))
    text = _blank(text, [m.span() for m in clocks])
    for m in _NUMBER.finditer(text):
        suffix = (m[1] or "").casefold()
        digits = re.match(r"[\d,.]+", m[0])[0].rstrip(".,").replace(",", "")  # type: ignore[index]
        scale = _SCALE.get(suffix, 1.0)
        value = round(float(digits) * scale, 9)
        places = len(digits.partition(".")[2])
        if not math.isfinite(value):
            continue
        rough = bool(_ROUGHLY.search(text[max(0, m.start() - 16) : m.start()]))
        degrees = suffix[-1] if suffix.startswith(("°", "degrees")) else ""
        percent = suffix in {"%", "percent"}
        figure = Figure(m[0].strip(), "number", value, places if scale == 1 else 0, percent, rough, degrees)
        found.append((m.start(), figure))
    if source:
        for m in _MONTH.finditer(text):  # "May 6" in a source supports 2024-05-06
            number = next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(m[1][:3]))
            found.append((m.start(), Figure(m[0], "number", float(number))))
        for m in _SPELLED.finditer(text):
            value = _WORDS[m[1].casefold()]
            if m[2] and value >= 20:
                value += _WORDS[m[2].casefold()]
            value *= {"hundred": 100.0, None: 1.0}.get(m[3] and m[3].casefold(), _SCALE.get((m[3] or "").casefold(), 1))
            found.append((m.start(), Figure(m[0], "number", float(value))))
    return sorted(found, key=lambda f: f[0])


def known(sources: Iterable[str]) -> Known:
    out = Known()
    for text in sources:
        for _, f in find(text, source=True):
            if f.kind == "id":
                out.ids.add(str(f.value))
            elif f.kind == "time":
                out.times.add(int(f.value))
                if f.either_half:
                    out.times.add((int(f.value) + 720) % 1440 if ":" not in f.text else int(f.value))
            else:
                out.numbers.add(float(f.value))
    return out


def unsupported(answer: str, sources: Iterable[str]) -> list[tuple[int, Figure]]:
    given = known(sources)
    return [(at, f) for at, f in find(answer) if not given.supports(f)]
