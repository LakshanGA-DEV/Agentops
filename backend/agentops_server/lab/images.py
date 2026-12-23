"""Small PNG test images drawn from a specification, so the ground truth is known exactly."""

from __future__ import annotations

import base64
import struct
import zlib
from typing import Any

COLOURS = {"red": (220, 40, 40), "green": (40, 160, 70), "blue": (40, 90, 220), "yellow": (240, 200, 40),
           "black": (20, 20, 20), "purple": (140, 60, 180)}  # fmt: skip
DIGITS = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001010010010",
    "8": "111101111101111", "9": "111101111001111", ".": "000000000000010",
}  # fmt: skip


class Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.w, self.h = width, height
        self.data = bytearray([255]) * (width * height * 3)

    def set(self, x: int, y: int, colour: tuple[int, int, int]) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.data[i : i + 3] = bytes(colour)

    def rect(self, x: int, y: int, w: int, h: int, colour: tuple[int, int, int]) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, colour)

    def shape(self, kind: str, cx: int, cy: int, r: int, colour: tuple[int, int, int]) -> None:
        for y in range(-r, r + 1):
            for x in range(-r, r + 1):
                inside = (
                    x * x + y * y <= r * r
                    if kind == "circle"
                    else abs(x) <= (y + r) / 2
                    if kind == "triangle"
                    else True
                )
                if inside:
                    self.set(cx + x, cy + y, colour)

    def number(self, text: str, x: int, y: int, scale: int, colour: tuple[int, int, int] = (20, 20, 20)) -> None:
        for index, char in enumerate(text):
            for i, bit in enumerate(DIGITS[char]):
                if bit == "1":
                    self.rect(x + (index * 4 + i % 3) * scale, y + (i // 3) * scale, scale, scale, colour)

    def png(self) -> bytes:
        rows = b"".join(b"\0" + bytes(self.data[y * self.w * 3 : (y + 1) * self.w * 3]) for y in range(self.h))

        def chunk(kind: bytes, body: bytes) -> bytes:
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

        header = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")
        )


def draw(spec: dict[str, Any]) -> bytes:
    canvas = Canvas(320, 240)
    if spec["kind"] == "shapes":
        for i, (shape, colour) in enumerate(spec["items"]):
            canvas.shape(shape, 45 + (i % 4) * 76, 55 + (i // 4) * 72, 24, COLOURS[colour])
    elif spec["kind"] == "bars":
        canvas.rect(20, 210, 280, 2, COLOURS["black"])
        for i, (colour, value) in enumerate(spec["items"]):
            canvas.rect(40 + i * 65, 210 - value * 18, 42, value * 18, COLOURS[colour])
    elif spec["kind"] == "receipt":
        for i, line in enumerate(spec["items"]):
            canvas.number(line, 40, 20 + i * 48, 6)
    else:
        raise ValueError(f"Unknown image kind {spec['kind']!r}")
    return canvas.png()


def attachment(value: Any) -> dict[str, str]:
    """Turn a case's image field into base64 for a provider: a drawing specification or a data URI."""
    if isinstance(value, dict):
        return {"mime": "image/png", "data": base64.b64encode(draw(value)).decode()}
    head, _, data = str(value).partition(",")
    mime = head.removeprefix("data:").removesuffix(";base64")
    if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"} or not data:
        raise ValueError("An image must be a PNG, JPEG, WebP or GIF data URI")
    base64.b64decode(data, validate=True)
    return {"mime": mime, "data": data}
