"""Bit-level helpers, classification and hexadecimal formatting for binary64.

Every value in floatlens travels as a 64-bit unsigned integer pattern, so the
library never depends on the host's float formatting or parsing to describe a
value.  ``struct`` is used only to move between a Python ``float`` and its
64 bits (``bits_of`` / ``float_of``).
"""
from __future__ import annotations

import struct

SIGN_MASK = 0x8000_0000_0000_0000
EXP_MASK = 0x7FF0_0000_0000_0000
MANT_MASK = 0x000F_FFFF_FFFF_FFFF
POS_INF = 0x7FF0_0000_0000_0000
QNAN = 0x7FF8_0000_0000_0000
ALL_BITS = 0xFFFF_FFFF_FFFF_FFFF


class FloatLensError(ValueError):
    """Base class for errors raised by floatlens for rejected input."""


class NotFiniteError(FloatLensError):
    """Raised when a finite binary64 value is required but inf/nan was given."""


def bits_of(x: float) -> int:
    """Return the 64-bit pattern of the binary64 ``x``."""
    return struct.unpack(">Q", struct.pack(">d", x))[0]


def float_of(bits: int) -> float:
    """Return the binary64 float whose 64-bit pattern is ``bits``."""
    return struct.unpack(">d", struct.pack(">Q", bits & ALL_BITS))[0]


def classify_bits(bits: int) -> str:
    """Classify a 64-bit pattern: zero, subnormal, normal, inf or nan."""
    bits &= ALL_BITS
    biased = (bits & EXP_MASK) >> 52
    mantissa = bits & MANT_MASK
    if biased == 0x7FF:
        return "nan" if mantissa else "inf"
    if biased == 0:
        return "zero" if mantissa == 0 else "subnormal"
    return "normal"


def is_finite_bits(bits: int) -> bool:
    """True for zero, subnormal and normal patterns."""
    return (bits & EXP_MASK) != EXP_MASK


def is_nan_bits(bits: int) -> bool:
    """True for any NaN pattern (quiet or signalling, any payload, any sign)."""
    return (bits & EXP_MASK) == EXP_MASK and (bits & MANT_MASK) != 0


def is_zero_bits(bits: int) -> bool:
    """True for +0.0 and -0.0."""
    return (bits & ~SIGN_MASK) == 0


def decode_bits(bits: int) -> dict:
    """Return the fields of a 64-bit pattern as a JSON-friendly dict.

    ``exponent`` is the unbiased exponent of the leading bit: ``biased - 1023``
    for normals, ``-1022`` for subnormals (they share the smallest normal
    exponent), and ``None`` for zero, inf and nan (where it is undefined).
    ``fraction_hex`` is the 13-nibble hexadecimal spelling of the mantissa
    field.
    """
    bits &= ALL_BITS
    sign = (bits >> 63) & 1
    biased = (bits & EXP_MASK) >> 52
    mantissa = bits & MANT_MASK
    kind = classify_bits(bits)
    if kind == "normal":
        exponent: int | None = biased - 1023
    elif kind == "subnormal":
        exponent = -1022
    else:
        exponent = None
    return {
        "sign": sign,
        "class": kind,
        "biased_exponent": biased,
        "exponent": exponent,
        "mantissa": mantissa,
        "fraction_hex": f"0x{mantissa:013x}",
        "bits": f"0x{bits:016x}",
        "hex_float": hex_float(bits),
    }


def hex_float(bits: int) -> str:
    """C99 / Python ``float.hex`` spelling of a 64-bit pattern.

    Examples: ``0x1.999999999999ap-4`` (0.1), ``0x0.0000000000001p-1022``
    (smallest subnormal), ``0x1.fffffffffffffp+1023`` (largest finite),
    ``0x0.0p+0`` (zero), ``inf``, ``-inf``, ``nan``, ``-nan``.
    """
    bits &= ALL_BITS
    sign = "-" if bits & SIGN_MASK else ""
    biased = (bits & EXP_MASK) >> 52
    mantissa = bits & MANT_MASK
    kind = classify_bits(bits)
    if kind == "inf":
        return f"{sign}inf"
    if kind == "nan":
        return f"{sign}nan"
    if kind == "zero":
        return f"{sign}0x0.0p+0"
    if kind == "normal":
        return f"{sign}0x1.{mantissa:013x}p{biased - 1023:+d}"
    # subnormal: leading digit 0, exponent fixed at the smallest normal's -1022
    return f"{sign}0x0.{mantissa:013x}p-1022"
