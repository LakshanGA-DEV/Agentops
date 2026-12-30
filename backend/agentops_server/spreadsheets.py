"""Writing cells that spreadsheet programs show as text."""

from __future__ import annotations

from typing import Any


def csv_safe(value: Any) -> Any:
    """Stop spreadsheet programs from running text that starts like a formula."""
    if isinstance(value, str) and (
        value[:1] in ("\t", "\r", "\n") or value.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20")
    ):
        return "'" + value
    return value
