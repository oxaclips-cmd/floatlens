"""Shared helpers for the floatlens test-suite (stdlib unittest only)."""
from __future__ import annotations

import os
import struct
import sys
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from floatlens.bits import bits_of, float_of  # noqa: E402


def big_str(n: int) -> str:
    """Decimal spelling of an int, whatever the interpreter's digit limit is.

    CPython 3.11+ refuses ``str(n)`` when ``n`` has more than
    ``sys.get_int_max_str_digits()`` decimal digits (4300 by default, but it
    can be configured as low as 640).  ``Decimal`` is exempt from that limit,
    so tests that need the spelling of a 750- or 1400-digit integer use this
    helper instead of ``str``.  It is an independent stdlib oracle: it does
    not call floatlens' own chunked conversion (``floatlens._digits``).
    """
    return str(Decimal(n))


def big_int(text: str) -> int:
    """Parse a string of ASCII decimal digits into an int under any digit limit."""
    return int(Decimal(text))


def bits_from_float(x: float) -> int:
    return bits_of(x)


def float_from_bits(bits: int) -> float:
    return float_of(bits)


def cpython_bits(text: str) -> int:
    """Oracle: CPython's own correctly rounded strtod, as a 64-bit pattern."""
    return struct.unpack(">Q", struct.pack(">d", float(text)))[0]


def random_bits(rng, kind: str) -> int:
    """Random 64-bit pattern of a requested class (finite, normal, subnormal, zero, inf, nan, all)."""
    sign = rng.getrandbits(1) << 63
    if kind == "all":
        return rng.getrandbits(64)
    if kind == "zero":
        return sign
    if kind == "inf":
        return sign | 0x7FF0_0000_0000_0000
    if kind == "nan":
        return sign | 0x7FF0_0000_0000_0000 | rng.getrandbits(52)
    if kind == "subnormal":
        return sign | (rng.getrandbits(52) or 1)
    if kind == "normal":
        return sign | (rng.randint(1, 0x7FE) << 52) | rng.getrandbits(52)
    if kind == "finite":
        return rng.choice([random_bits(rng, "normal"), random_bits(rng, "subnormal"), random_bits(rng, "zero")])
    raise ValueError(kind)


def random_decimal_string(rng, *, min_digits: int = 1, max_digits: int = 25, min_exp: int = -340, max_exp: int = 310) -> str:
    """A random decimal literal inside the strict grammar."""
    ndig = rng.randint(min_digits, max_digits)
    digits = "".join(rng.choice("0123456789") for _ in range(ndig))
    if set(digits) == {"0"}:
        digits = "1" + digits[1:]
    style = rng.random()
    exp = rng.randint(min_exp, max_exp)
    if style < 0.3:
        body = digits + "e" + str(exp)
    elif style < 0.6:
        body = digits[0] + "." + digits[1:] + "e" + str(exp)
    else:
        point = rng.randint(0, len(digits))
        body = digits[:point] + "." + digits[point:] if point else "." + digits
        exp = 0
    if rng.random() < 0.15 and body[0] not in ".":
        body = "0" * rng.randint(1, 3) + body
    prefix = rng.choice(["", "", "", "-", "+"])
    if "e" in body:
        mantissa, _, exp_text = body.partition("e")
        exp_sign = "-" if exp_text.startswith("-") else rng.choice(["", "+"])
        return prefix + mantissa + rng.choice("eE") + exp_sign + exp_text.lstrip("-")
    return prefix + body
