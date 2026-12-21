"""Strict decimal-literal parser for IEEE 754 binary64 (correctly rounded).

Grammar (ASCII only; no surrounding whitespace; no underscores):

    literal  = [sign] (number | special)
    sign     = "+" | "-"
    number   = (digits ["." [digits]] | "." digits) [("e" | "E") [sign] digits]
    special  = "inf" | "infinity" | "nan"                (case-insensitive)

Anything else is rejected with :class:`ParseError`.  In particular this parser
is deliberately stricter than CPython's ``float()``: whitespace around the
literal and ``_`` digit separators are rejected (see README, "Limits").

The rounding is exact.  The literal is turned into a rational
``D * 10**e10`` with ``D`` an integer of at most :data:`MAX_SIGNIFICANT_DIGITS`
digits, then rounded by :func:`floatlens.rounding.round_ratio_to_bits`, which
compares the value against the two neighbouring binary64 values as integers.
No float arithmetic or ``Decimal`` rounding is involved.
"""
from __future__ import annotations

import re

from ._digits import decimal_to_int
from .bits import POS_INF, QNAN, SIGN_MASK, float_of
from .rounding import round_ratio_to_bits

#: Significant digits kept before the remaining digits are collapsed to a
#: sticky tail.  Every binary64 rounding midpoint is an odd multiple of a
#: power of two: u * 2**p with u odd, 1 <= u <= 2**54 - 1, -1075 <= p <= 970
#: (-1075 is the subnormal grid, 970 the overflow midpoint).  For p < 0 the
#: value is u * 5**(-p) / 10**(-p), and u * 5**(-p) is odd, so the number of
#: significant decimal digits is the digit count of u * 5**(-p) -- monotone
#: in both u and -p.  The maximum is therefore at u = 2**54 - 1, p = -1075:
#: (2**54 - 1) * 5**1075 has exactly 768 digits.  (For p >= 0 the value is at
#: most (2**54 - 1) * 2**970 < 10**309, at most 309 digits.)  A literal with
#: more than 800 significant digits therefore cannot sit on a midpoint, and
#: replacing its tail by a single non-zero digit in the last kept place cannot
#: move it across a midpoint (see ``parse_bits``).  The bound is pinned by
#: ``test_parse.TestMidpointDigitBound.test_every_midpoint_fits_in_the_sticky_tail_budget``.
MAX_SIGNIFICANT_DIGITS = 800

# Exponents beyond this magnitude are saturated: 10**1e12 is far outside the
# binary64 range, so the sign of the exponent alone decides the outcome.
_EXPONENT_CAP = 10 ** 12

_NUMBER_RE = re.compile(r"([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?\Z", re.ASCII)
_SPECIAL_RE = re.compile(r"([+-]?)(inf|infinity|nan)\Z", re.ASCII | re.IGNORECASE)


class ParseError(ValueError):
    """Raised when the input text is not a literal of the accepted grammar."""


def _parse_exponent(text: str) -> int:
    """Parse exponent digits, saturating to +-10**12 so huge exponents stay cheap."""
    sign = 1
    if text[0] in "+-":
        sign = -1 if text[0] == "-" else 1
        text = text[1:]
    digits = text.lstrip("0") or "0"
    if len(digits) > 12:
        return sign * _EXPONENT_CAP
    value = int(digits)
    return sign * min(value, _EXPONENT_CAP)


def parse_bits(text: str) -> int:
    """Return the 64-bit pattern of the binary64 nearest to decimal literal ``text``.

    Round to nearest, ties to even.  ``'inf'``/``'infinity'``/``'nan'`` (any case,
    optional sign) are accepted; a sign on ``nan`` sets the sign bit of the
    quiet NaN pattern.  Raises :class:`ParseError` for anything else.
    """
    if not isinstance(text, str):
        raise ParseError(f"expected text, got {type(text).__name__}")
    m = _SPECIAL_RE.match(text)
    if m:
        sign, word = m.group(1), m.group(2).lower()
        sign_bit = SIGN_MASK if sign == "-" else 0
        return sign_bit | (QNAN if word == "nan" else POS_INF)

    m = _NUMBER_RE.match(text)
    if not m:
        if text == "":
            raise ParseError("empty input")
        if text.strip() == "":
            raise ParseError("whitespace-only input")
        shown = text if len(text) <= 120 else f"{text[:120]}... ({len(text)} chars)"
        # ``{shown!r}`` escapes non-ASCII as \x.. / \u....  A 120-char prefix can
        # therefore grow four times; shorten the prefix so the diagnostic stays
        # one short line whatever the input contains.
        if len(shown) > 60:
            prefix = shown[:60] if len(text) > 120 else shown[:20]
            suffix = f"... ({len(text)} chars)" if len(text) > 120 else "..."
            shown = f"{prefix}{suffix}"
        raise ParseError(f"not a decimal literal: {shown!r}")

    sign_text, int_part, frac_part, bare_frac, exp_text = m.groups()
    sign = 1 if sign_text == "-" else 0
    if bare_frac is not None:        # ".5" form
        int_part, frac_part = "", bare_frac
    frac_part = frac_part or ""

    digits = (int_part + frac_part).lstrip("0")
    if not digits:
        return sign << 63             # zero, with the sign of the literal

    exp_value = _parse_exponent(exp_text) if exp_text is not None else 0
    e10 = exp_value - len(frac_part)

    stripped = digits.rstrip("0")
    e10 += len(digits) - len(stripped)
    digits = stripped

    # Early range decisions keep huge exponents cheap: no 10**e10 is ever built
    # for a value that is obviously out of range.
    ndig = len(digits)
    if ndig + e10 >= 310:             # value >= 10**309 > overflow threshold
        return (sign << 63) | POS_INF
    if ndig + e10 <= -325:            # value < 10**-325 < 2**-1075 (underflow tie)
        return sign << 63

    if ndig > MAX_SIGNIFICANT_DIGITS:
        drop = ndig - MAX_SIGNIFICANT_DIGITS
        kept, dropped = digits[:MAX_SIGNIFICANT_DIGITS], digits[MAX_SIGNIFICANT_DIGITS:]
        # Value is kept.dropped * 10**(e10 - drop), i.e. kept * 10**(e10 + drop)
        # plus a tail below 10**(e10 + drop).
        e10 += drop
        if set(dropped) != {"0"}:
            # The tail is non-zero.  Every binary64 rounding midpoint has at
            # most 768 significant decimal digits, so the true value cannot be
            # a midpoint, and the only midpoints that could share the 800-digit
            # prefix are the two endpoints of (kept, kept + 1).  Move one
            # decimal place right and use kept.1 (801 digits), which lies
            # strictly inside that interval on the same side of any endpoint
            # midpoint as the true value, hence rounds identically.
            mantissa = decimal_to_int(kept + "1")
            e10 -= 1
        else:
            mantissa = decimal_to_int(kept)
    else:
        mantissa = decimal_to_int(digits)
    if e10 >= 0:
        return round_ratio_to_bits(sign, mantissa * 10 ** e10, 1)
    return round_ratio_to_bits(sign, mantissa, 10 ** (-e10))


def parse(text: str) -> float:
    """Return the binary64 float nearest to decimal literal ``text``."""
    return float_of(parse_bits(text))
