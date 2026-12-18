"""Exact summation of binary64 values with a correctly rounded result.

Every binary64 is an integer multiple of ``2**-1074`` (the smallest subnormal),
so a sum of binary64 values is exact when computed as an integer count ``N``
of those units: ``sum = N * 2**-1074``.  The correctly rounded sum is then a
single call to the integer rounding engine.

This is the "why is 0.1 + 0.2 not 0.3?" explainer:

>>> s = exact_sum([0.1, 0.2])
>>> s.exact
'0.3000000000000000166533453693773481063544750213623046875'
>>> s.rounded
0.30000000000000004
>>> s.matches_naive
True
>>> s.rounded == 0.3
False
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .bits import POS_INF, SIGN_MASK, bits_of, classify_bits, float_of
from .exact import dyadic_parts, exact_dyadic
from .rounding import round_ratio_to_bits

_UNIT = 1 << 1074  # 2**1074: denominator of one 2**-1074 unit


@dataclass(frozen=True)
class ExactSum:
    """Result of :func:`exact_sum`.  All fields are JSON-friendly."""

    inputs: tuple[str, ...]      # shortest repr of each input as given
    exact: str                   # exact decimal expansion of the mathematical sum
    rounded: float               # correctly rounded sum (ties-to-even)
    rounded_bits: str            # 0x + 16 hex digits of ``rounded``
    naive: float                 # left-to-right float addition
    matches_naive: bool          # naive == rounded bit-for-bit
    overflow: bool               # True if the exact sum is finite but rounds to inf

    def as_dict(self) -> dict:
        from .dragon4 import format_bits

        return {
            "inputs": list(self.inputs),
            "exact": self.exact,
            "rounded": format_bits(bits_of(self.rounded)),
            "rounded_bits": self.rounded_bits,
            "naive": format_bits(bits_of(self.naive)),
            "matches_naive": self.matches_naive,
            "overflow": self.overflow,
        }


def _shortest(x: float) -> str:
    from .dragon4 import format_bits

    return format_bits(bits_of(x))


def _naive_sum(values: Sequence[float]) -> float:
    total = 0.0
    for v in values:
        total += v
    return total


def _coerce(value: object) -> float:
    """Convert one input to binary64; anything that is not a real number is rejected."""
    if isinstance(value, float):
        return value
    if isinstance(value, (int, bool)) or hasattr(type(value), "__float__"):
        try:
            return float(value)  # type: ignore[arg-type]
        except OverflowError:
            raise ValueError("input integer is too large to be represented as a binary64") from None
    raise TypeError(f"exact_sum inputs must be real numbers, got {type(value).__name__}")


def exact_sum(values: Iterable[float]) -> ExactSum:
    """Sum binary64 ``values`` exactly, then round once to nearest-even.

    Special values follow IEEE 754 for sums: any NaN input gives NaN; +inf and
    -inf both present gives NaN; otherwise the infinities dominate.  The exact
    decimal expansion in the result is meaningful whenever the exact sum is
    finite (even if it overflows binary64: see ``overflow``).
    """
    vals = tuple(_coerce(v) for v in values)
    inputs = tuple(_shortest(v) for v in vals)

    kinds = [classify_bits(bits_of(v)) for v in vals]
    if "nan" in kinds:
        return _special(inputs, vals, float("nan"))
    has_pos_inf = any(bits_of(v) == POS_INF for v in vals)
    has_neg_inf = any(bits_of(v) == (SIGN_MASK | POS_INF) for v in vals)
    if has_pos_inf and has_neg_inf:
        return _special(inputs, vals, float("nan"))
    if has_pos_inf:
        return _special(inputs, vals, float("inf"))
    if has_neg_inf:
        return _special(inputs, vals, float("-inf"))

    total_units = 0
    for v in vals:
        sign, m, e2 = dyadic_parts(bits_of(v))
        if m:
            units = m << (e2 + 1074)
            total_units += -units if sign else units

    negative = total_units < 0
    magnitude = -total_units if negative else total_units
    exact = exact_dyadic(1 if negative else 0, magnitude, -1074)
    rounded_bits = round_ratio_to_bits(1 if negative else 0, magnitude, _UNIT)
    rounded = float_of(rounded_bits)
    naive = _naive_sum(vals)
    overflow = classify_bits(rounded_bits) == "inf"
    return ExactSum(
        inputs=inputs,
        exact=exact,
        rounded=rounded,
        rounded_bits=f"0x{rounded_bits:016x}",
        naive=naive,
        matches_naive=bits_of(naive) == rounded_bits,
        overflow=overflow,
    )


def _special(inputs: tuple[str, ...], vals: Sequence[float], result: float) -> ExactSum:
    bits = bits_of(result)
    naive = _naive_sum(vals)
    is_nan = result != result
    exact = "nan" if is_nan else ("inf" if result > 0 else "-inf")
    if is_nan:
        # Any NaN payload counts as the same answer: a NaN input can propagate a
        # different payload through left-to-right addition than through the
        # short-circuit above, and that is not a disagreement about the value.
        agrees = naive != naive
    else:
        agrees = bits_of(naive) == bits
    return ExactSum(
        inputs=inputs,
        exact=exact,
        rounded=result,
        rounded_bits=f"0x{bits:016x}",
        naive=naive,
        matches_naive=agrees,
        overflow=False,
    )
