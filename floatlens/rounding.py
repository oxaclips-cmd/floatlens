"""Exact rounding of a non-negative rational number to IEEE 754 binary64.

This is the single rounding engine shared by decimal parsing (``decimal_parse``)
and exact summation (``exactsum``).  It uses integer arithmetic only: no float
arithmetic and no ``Decimal`` is involved in any rounding decision.

Rounding rule: round to nearest, ties to even, with gradual underflow
(subnormals) and overflow to +infinity.
"""
from __future__ import annotations

from .bits import MANT_MASK, POS_INF

_TWO52 = 1 << 52
_TWO53 = 1 << 53


def floor_log2_ratio(num: int, den: int) -> int:
    """Return floor(log2(num / den)) for positive integers ``num``, ``den``.

    The estimate from the two bit lengths is either exact or one too high,
    because 2**(bn-1) <= num < 2**bn and 2**(bd-1) <= den < 2**bd.
    """
    k = num.bit_length() - den.bit_length()
    if k >= 0:
        too_high = num < (den << k)
    else:
        too_high = (num << -k) < den
    return k - 1 if too_high else k


def _round_half_even(q: int, r: int, m: int) -> int:
    """Round q + r/m to the nearest integer, ties to even (0 <= r < m)."""
    twice = r << 1
    if twice > m or (twice == m and (q & 1)):
        return q + 1
    return q


def round_ratio_to_bits(sign: int, num: int, den: int) -> int:
    """Correctly round the exact non-negative rational ``num / den`` to binary64.

    ``sign`` is 0 or 1 and is applied to the result (including to a zero
    result, so ``round_ratio_to_bits(1, 0, 1)`` is ``-0.0``).  ``num >= 0`` and
    ``den > 0`` are required.

    The algorithm works in three steps:

    1. Find ``k = floor(log2(num/den))`` exactly.
    2. Normal range (``k >= -1022``): round ``num/den * 2**(52-k)`` to an
       integer mantissa ``q`` in ``[2**52, 2**53]``.  A carry out of 53 bits
       bumps the exponent, and an exponent past 1023 overflows to infinity.
    3. Subnormal range (``k < -1022``): round ``num/den * 2**1074`` to an
       integer ``q`` on the fixed ``2**-1074`` grid.  ``q == 2**52`` is the
       smallest normal (biased exponent 1, zero fraction); anything smaller is
       a subnormal or zero.  Values below ``2**-1075`` (``k < -1075``) always
       round to zero; the exact tie ``2**-1075`` is even (zero), so it does
       too.
    """
    if num < 0 or den <= 0:
        raise ValueError("round_ratio_to_bits needs num >= 0 and den > 0")
    sign_bit = (sign & 1) << 63
    if num == 0:
        return sign_bit

    k = floor_log2_ratio(num, den)
    if k > 1023:
        return sign_bit | POS_INF

    if k >= -1022:
        shift = 52 - k
        if shift >= 0:
            n, m = num << shift, den
        else:
            n, m = num, den << -shift
        q, r = divmod(n, m)
        q = _round_half_even(q, r, m)
        if q == _TWO53:
            q >>= 1
            k += 1
        if k > 1023:
            return sign_bit | POS_INF
        return sign_bit | ((k + 1023) << 52) | (q & MANT_MASK)

    # Subnormal grid: value = q * 2**-1074, q in [0, 2**52].
    q, r = divmod(num << 1074, den)
    q = _round_half_even(q, r, den)
    # q == 2**52 is the encoding of the smallest normal (biased exponent 1).
    return sign_bit | q
