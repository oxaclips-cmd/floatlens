"""Exact decimal expansion and full breakdown of binary64 values.

Every finite binary64 is a dyadic rational ``m * 2**e2``, so its decimal
expansion is finite.  The expansion is computed with integer arithmetic only:
``m * 2**e2 == m * 5**(-e2) / 10**(-e2)`` for negative ``e2``.
"""
from __future__ import annotations

from ._digits import int_to_decimal
from .bits import (
    MANT_MASK,
    NotFiniteError,
    bits_of,
    classify_bits,
    decode_bits,
)


def dyadic_parts(bits: int) -> tuple[int, int, int]:
    """Return ``(sign, m, e2)`` with value == (-1)**sign * m * 2**e2 for a finite pattern.

    Zero returns ``(sign, 0, 0)``.  Subnormals use ``e2 = -1074``; normals use
    ``e2 = biased - 1075`` and an implicit leading 1 in ``m``.
    """
    if classify_bits(bits) in ("inf", "nan"):
        raise NotFiniteError("value is not finite")
    sign = (bits >> 63) & 1
    biased = (bits >> 52) & 0x7FF
    frac = bits & MANT_MASK
    if biased == 0:
        return sign, frac, (-1074 if frac else 0)
    return sign, (1 << 52) | frac, biased - 1075


def exact_dyadic(sign: int, m: int, e2: int) -> str:
    """Exact decimal expansion of (-1)**sign * m * 2**e2 (m >= 0)."""
    if m == 0:
        return "-0.0" if sign else "0.0"
    prefix = "-" if sign else ""
    if e2 >= 0:
        return f"{prefix}{int_to_decimal(m << e2)}.0"
    places = -e2
    digits = int_to_decimal(m * 5 ** places)
    if len(digits) > places:
        whole, frac = digits[:-places], digits[-places:]
    else:
        whole, frac = "0", "0" * (places - len(digits)) + digits
    frac = frac.rstrip("0") or "0"
    return f"{prefix}{whole}.{frac}"


def exact_decimal(x: float) -> str:
    """Return the exact decimal expansion of the finite binary64 ``x``.

    >>> exact_decimal(0.1)
    '0.1000000000000000055511151231257827021181583404541015625'
    >>> exact_decimal(0.5)
    '0.5'
    >>> exact_decimal(-0.0)
    '-0.0'
    Raises :class:`NotFiniteError` for inf and nan.
    """
    sign, m, e2 = dyadic_parts(bits_of(x))
    return exact_dyadic(sign, m, e2)


def breakdown(x: float) -> dict:
    """Return the full field-by-field description of ``x`` as a JSON-friendly dict.

    Fields: ``sign`` (0/1), ``class`` (zero/subnormal/normal/inf/nan),
    ``biased_exponent``, ``exponent`` (unbiased, None where undefined),
    ``mantissa`` (integer field, implicit bit excluded), ``fraction_hex``,
    ``bits`` (0x + 16 hex digits), ``hex_float``, ``shortest`` (shortest
    round-trip decimal) and ``exact`` (exact decimal expansion or None).
    """
    bits = bits_of(x)
    out = decode_bits(bits)
    from .dragon4 import format_bits

    out["shortest"] = format_bits(bits)
    out["exact"] = exact_dyadic(*dyadic_parts(bits)) if classify_bits(bits) not in ("inf", "nan") else None
    return out
