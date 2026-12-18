"""floatlens: a from-scratch, big-integer-only IEEE 754 binary64 toolkit.

Public API
----------
parse_bits(text)      decimal text -> 64-bit pattern (correctly rounded, ties-to-even)
parse(text)           decimal text -> float
format_bits(bits)     64-bit pattern -> shortest round-trip decimal string
format_float(x)       float -> shortest round-trip decimal string
exact_decimal(x)      exact decimal expansion of a finite binary64
breakdown(x)          sign / exponent / mantissa / class / hex float
hex_float(x)          C99-style hexadecimal float
next_float(x), prev_float(x), ulp(x), ulp_distance(a, b)
exact_sum(values)     exact sum of binary64 values + correctly rounded result
"""
from __future__ import annotations

from .bits import (
    FloatLensError,
    NotFiniteError,
    bits_of,
    classify_bits,
    decode_bits,
    float_of,
    hex_float,
)
from .decimal_parse import ParseError, parse, parse_bits
from .dragon4 import format_bits, format_float, shortest_digits
from .exact import breakdown, exact_decimal
from .exactsum import ExactSum, exact_sum
from .ulp import next_float, prev_float, ulp, ulp_distance

__version__ = "0.1.0"

__all__ = [
    "FloatLensError",
    "NotFiniteError",
    "ParseError",
    "ExactSum",
    "bits_of",
    "breakdown",
    "classify_bits",
    "decode_bits",
    "exact_decimal",
    "exact_sum",
    "float_of",
    "format_bits",
    "format_float",
    "hex_float",
    "next_float",
    "parse",
    "parse_bits",
    "prev_float",
    "shortest_digits",
    "ulp",
    "ulp_distance",
    "__version__",
]
