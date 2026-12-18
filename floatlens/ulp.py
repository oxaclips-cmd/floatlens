"""Neighbours, ULP and ULP distance on the binary64 number line.

The key trick is the *ordered index*: map a finite pattern to an integer that
grows by exactly one between consecutive representable values.  Non-negative
values have index equal to their bit pattern; negative values have index
``-(bits without the sign bit)``.  Both zeros map to index 0.
"""
from __future__ import annotations

from .bits import (
    EXP_MASK,
    MANT_MASK,
    POS_INF,
    SIGN_MASK,
    NotFiniteError,
    bits_of,
    classify_bits,
    decode_bits,
    float_of,
)


def _ordered_index(bits: int) -> int:
    """Monotone integer index of a finite pattern (NaN is rejected)."""
    if classify_bits(bits) == "nan":
        raise NotFiniteError("NaN has no position on the number line")
    if bits & SIGN_MASK:
        return -(bits & ~SIGN_MASK)
    return bits


def _bits_from_index(index: int) -> int:
    if index < 0:
        return SIGN_MASK | (-index)
    return index


def next_float(x: float) -> float:
    """The next representable binary64 above ``x``.

    ``next_float(+inf) == +inf``; NaN raises :class:`NotFiniteError`.
    ``next_float(-0.0)`` is the smallest positive subnormal (5e-324).
    """
    bits = bits_of(x)
    kind = classify_bits(bits)
    if kind == "nan":
        raise NotFiniteError("NaN has no next value")
    if bits == POS_INF:
        return x
    return float_of(_bits_from_index(_ordered_index(bits) + 1))


def prev_float(x: float) -> float:
    """The previous representable binary64 below ``x`` (mirror of :func:`next_float`)."""
    bits = bits_of(x)
    kind = classify_bits(bits)
    if kind == "nan":
        raise NotFiniteError("NaN has no previous value")
    if bits == (SIGN_MASK | POS_INF):
        return x
    return float_of(_bits_from_index(_ordered_index(bits) - 1))


def ulp(x: float) -> float:
    """Unit in the last place of the finite binary64 ``x``.

    For a normal value with unbiased exponent ``e`` this is ``2**(e - 52)``,
    the gap to the next value above it.  For subnormals and zero it is
    ``2**-1074`` (the smallest subnormal), which is also the convention
    Python's ``math.ulp`` uses.  inf and nan raise :class:`NotFiniteError`.
    """
    bits = bits_of(x)
    kind = classify_bits(bits)
    if kind in ("inf", "nan"):
        raise NotFiniteError(f"ulp of {kind} is undefined")
    if kind in ("zero", "subnormal"):
        return float_of(1)                    # 2**-1074 = smallest subnormal
    exponent = decode_bits(bits)["exponent"]
    assert exponent is not None
    ulp_exponent = exponent - 52
    if ulp_exponent < -1022:                  # a subnormal power of two
        return float_of(1 << (ulp_exponent + 1074))
    return float_of((ulp_exponent + 1023) << 52)


def ulp_distance(a: float, b: float) -> int:
    """Signed number of representable steps from ``a`` to ``b`` (positive if b > a).

    ``ulp_distance(1.0, 1.0000000000000002) == 1``; ``ulp_distance(0.0, -0.0) == 0``;
    infinities sit one step beyond the largest finite values, so
    ``ulp_distance(max_float, inf) == 1``.  NaN raises :class:`NotFiniteError`.
    """
    return _ordered_index(bits_of(b)) - _ordered_index(bits_of(a))
