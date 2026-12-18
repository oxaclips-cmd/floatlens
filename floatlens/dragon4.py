"""Shortest round-trip binary64 -> decimal formatting (Burger-Dybvig / Dragon4).

For a finite binary64 value ``v`` the algorithm finds the decimal with the
fewest significant digits that parses back to ``v`` under round-to-nearest,
ties-to-even.  Such decimals are exactly the points of the rounding interval
``[v-, v+]``: the midpoints between ``v`` and its two neighbours, where a
midpoint belongs to the interval iff ``v`` has an even mantissa (ties-to-even).

All arithmetic is on Python integers: the value is carried as the rational
``r / s`` (with the binary exponent folded in) and each digit is produced by
one integer division ``divmod(r * 10, s)``.
"""
from __future__ import annotations

from .bits import MANT_MASK, SIGN_MASK, bits_of, classify_bits

# CPython's repr() notation thresholds, matched deliberately (see README).
_SCI_BELOW = -4      # use scientific notation when decimal exponent < -4
_SCI_FROM = 16       # ... or >= 16


def _decompose(bits: int) -> tuple[int, int, bool]:
    """Return ``(m, e2, asymmetric)`` for a finite non-zero pattern: value = m * 2**e2.

    ``asymmetric`` is true when the gap below the value is half the gap above
    it: the first value of a binade above the smallest normal binade (the
    previous binade has half the spacing).  Subnormals and the smallest normal
    binade are uniform, so they are symmetric.
    """
    biased = (bits >> 52) & 0x7FF
    frac = bits & MANT_MASK
    if biased == 0:                       # subnormal
        return frac, -1074, False
    asymmetric = biased > 1 and frac == 0
    return (1 << 52) | frac, biased - 1075, asymmetric


def _decimal_exponent(r: int, s: int) -> int:
    """Return the unique k with 10**(k-1) <= r/s < 10**k, for positive integers."""
    k = ((r.bit_length() - s.bit_length()) * 30103) // 100000  # ~ floor(log10(2**d))
    while True:
        if k - 1 >= 0:
            if r < s * 10 ** (k - 1):
                k -= 1
                continue
        elif r * 10 ** (1 - k) < s:
            k -= 1
            continue
        if k >= 0:
            if r >= s * 10 ** k:
                k += 1
                continue
        elif r * 10 ** (-k) >= s:
            k += 1
            continue
        return k


def _emit(digits: list[int], carry: int) -> bool:
    """Append the final digit ``carry`` (0..10); ``10`` propagates a carry leftwards.

    Returns True if the carry ran off the front and a leading 1 was inserted
    (in which case the decimal exponent must grow by one).
    """
    if carry != 10:
        digits.append(carry)
        return False
    i = len(digits) - 1
    while i >= 0:
        digits[i] += 1
        if digits[i] < 10:
            return False
        digits[i] = 0
        i -= 1
    digits.insert(0, 1)
    return True


def shortest_digits(bits: int) -> tuple[list[int], int]:
    """Return ``(digits, k)`` for a finite non-zero pattern.

    ``digits`` are the significant decimal digits (no trailing zero unless the
    list is ``[0]``-free, i.e. always length >= 1, first digit non-zero) and
    ``k`` is such that the value is ``d0.d1...d(n-1) * 10**(k-1)``.
    """
    kind = classify_bits(bits)
    if kind in ("zero", "inf", "nan"):
        raise ValueError(f"shortest_digits needs a finite non-zero value, got {kind}")

    m, e2, asymmetric = _decompose(bits)
    even = (m & 1) == 0  # midpoints round to the even mantissa, so they belong to v

    # value = r/s, upper boundary = (r + mhi)/s, lower boundary = (r - mlo)/s
    # (an extra factor of 4 keeps the half-ulp margins integral in both cases)
    r = 4 * m
    if e2 >= 0:
        r <<= e2
        s = 4
        mhi = 2 << e2                        # 4 * ulp/2, ulp = 2**e2
        mlo = (1 << e2) if asymmetric else mhi   # 4 * ulp_below/2
    else:
        s = 4 << (-e2)
        mhi = 2
        mlo = 1 if asymmetric else 2

    k = _decimal_exponent(r, s)
    # Scale so that 1 <= r/s < 10: the first digit is floor(r/s).  The edge
    # margins must stay in the same ratio to r, so scale r:mhi:mlo together
    # (numerator) or s alone (denominator).
    e10 = k - 1
    if e10 >= 0:
        s *= 10 ** e10
    else:
        scale = 10 ** (-e10)
        r *= scale
        mhi *= scale
        mlo *= scale

    digits: list[int] = []
    while True:
        q, r = divmod(r, s)
        at_low = r <= mlo if even else r < mlo            # truncation is inside v's interval
        at_high = r + mhi >= s if even else r + mhi > s   # rounding up is inside v's interval
        if not at_low and not at_high:
            digits.append(q)
            r *= 10
            mhi *= 10
            mlo *= 10
            continue
        if at_low and not at_high:
            digits.append(q)
            break
        if at_high and not at_low:
            if _emit(digits, q + 1):
                k += 1
            break
        # Both ends are acceptable: take the closer one, ties to an even last digit.
        twice = 2 * r
        if twice < s:
            digits.append(q)
        elif twice > s:
            if _emit(digits, q + 1):
                k += 1
        elif _emit(digits, q if (q & 1) == 0 else q + 1):
            k += 1
        break

    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
    return digits, k


def _render(digits: list[int], k: int) -> str:
    """Render digits + exponent using CPython repr() notation conventions."""
    e10 = k - 1
    n = len(digits)
    text = "".join(map(str, digits))
    if e10 < _SCI_BELOW or e10 >= _SCI_FROM:
        mantissa = text[0] + ("." + text[1:] if n > 1 else "")
        return f"{mantissa}e{'+' if e10 >= 0 else '-'}{abs(e10):02d}"
    if e10 >= 0:
        if n > e10 + 1:
            return text[: e10 + 1] + "." + text[e10 + 1 :]
        return text + "0" * (e10 + 1 - n) + ".0"
    return "0." + "0" * (-e10 - 1) + text


def format_bits(bits: int) -> str:
    """Shortest decimal string that parses back to ``bits`` (finite values).

    Non-finite patterns render as ``inf``, ``-inf`` or ``nan`` (the sign and
    payload of a NaN are not rendered, matching CPython's ``repr``).  Zero
    renders as ``0.0`` or ``-0.0``.
    """
    kind = classify_bits(bits)
    sign = "-" if bits & SIGN_MASK else ""
    if kind == "nan":
        return "nan"
    if kind == "inf":
        return sign + "inf"
    if kind == "zero":
        return sign + "0.0"
    digits, k = shortest_digits(bits)
    return sign + _render(digits, k)


def format_float(x: float) -> str:
    """Shortest decimal string that parses back to the binary64 ``x``."""
    return format_bits(bits_of(x))
