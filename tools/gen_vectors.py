#!/usr/bin/env python3
"""Generate frozen oracle vectors for the floatlens test-suite.

Development tool only: the generated JSON files in ``tests/vectors/`` are
committed, so running the tests (``python run_tests.py``) never needs Go or
this script.  Two independent oracles are used:

* CPython 3.13's own correctly rounded conversions (``float()``, ``repr()``,
  ``Decimal.from_float``, ``math.nextafter``, ``math.ulp``, ``math.fsum``).
* Go's ``strconv.ParseFloat`` / ``strconv.FormatFloat`` (Go 1.26.5), whose
  strtod and shortest-formatter (Ryū-style, Eisel-Lemire) are a separate
  implementation written in another language.

Usage::

    python tools/gen_vectors.py              # regenerate everything (needs go)
    python tools/gen_vectors.py --no-go      # CPython vectors only
    python tools/gen_vectors.py --check      # regenerate to memory and diff on disk

Everything is seeded, so a rerun on the same toolchain versions is
byte-for-byte identical.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from decimal import Decimal
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "tests", "vectors")
SEED = 20261219

GO_SOURCE = r'''package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"strconv"
	"strings"
)

type Req struct {
	Op   string `json:"op"`
	Text string `json:"text,omitempty"`
	Bits string `json:"bits,omitempty"`
}

type Resp struct {
	Ok     bool   `json:"ok"`
	Bits   string `json:"bits,omitempty"`
	Digits string `json:"digits,omitempty"`
	Neg    bool   `json:"neg"`
	Exp    int    `json:"exp"`
	Err    string `json:"err,omitempty"`
}

func main() {
	dec := json.NewDecoder(bufio.NewReaderSize(os.Stdin, 1<<22))
	out := bufio.NewWriterSize(os.Stdout, 1<<22)
	enc := json.NewEncoder(out)
	for {
		var req Req
		if err := dec.Decode(&req); err != nil {
			break
		}
		var resp Resp
		switch req.Op {
		case "parse":
			f, err := strconv.ParseFloat(req.Text, 64)
			if err != nil {
				if ne, ok := err.(*strconv.NumError); ok && ne.Err == strconv.ErrRange {
					// Underflow/overflow still yields the correctly rounded value.
					resp.Ok = true
					resp.Bits = fmt.Sprintf("0x%016x", math.Float64bits(f))
				} else {
					resp.Err = err.Error()
				}
			} else {
				resp.Ok = true
				resp.Bits = fmt.Sprintf("0x%016x", math.Float64bits(f))
			}
		case "format":
			hex := strings.TrimPrefix(strings.TrimPrefix(req.Bits, "0x"), "0X")
			u, err := strconv.ParseUint(hex, 16, 64)
			if err != nil {
				resp.Err = err.Error()
				break
			}
			f := math.Float64frombits(u)
			if math.IsNaN(f) || math.IsInf(f, 0) || f == 0 {
				resp.Err = "non-finite or zero"
				break
			}
			s := strconv.FormatFloat(f, 'e', -1, 64)
			mant, expStr, ok := strings.Cut(s, "e")
			if !ok {
				resp.Err = "unexpected format " + s
				break
			}
			e, err := strconv.Atoi(expStr)
			if err != nil {
				resp.Err = err.Error()
				break
			}
			resp.Ok = true
			// FormatFloat puts the sign in front of the mantissa (e.g. "-5e-324");
			// keep it as its own field so Digits is the bare digit string.
			resp.Neg = strings.HasPrefix(mant, "-")
			resp.Digits = strings.Replace(strings.TrimPrefix(mant, "-"), ".", "", 1)
			resp.Exp = e
		default:
			resp.Err = "unknown op"
		}
		if err := enc.Encode(resp); err != nil {
			os.Exit(1)
		}
	}
	if err := out.Flush(); err != nil {
		os.Exit(1)
	}
}
'''


def bits_of(x: float) -> int:
    return struct.unpack(">Q", struct.pack(">d", x))[0]


def float_of(bits: int) -> float:
    return struct.unpack(">d", struct.pack(">Q", bits))[0]


def hex64(bits: int) -> str:
    return f"0x{bits:016x}"


def next_up(bits: int) -> int:
    """Next pattern towards +infinity on the ordered line (both zeros == 0)."""
    if bits & 0x8000_0000_0000_0000:
        return bits & ~0x8000_0000_0000_0000  # negative: toward zero is +1 in magnitude
    return bits + 1


def next_down(bits: int) -> int:
    if bits & 0x8000_0000_0000_0000:
        return bits + 1
    if bits == 0:
        return 0x8000_0000_0000_0001
    return bits - 1


def exact_decimal_str(bits: int) -> str:
    """Exact decimal expansion in floatlens's format, via Decimal.from_float."""
    x = float_of(bits)
    if x == 0.0:
        return "-0.0" if bits >> 63 else "0.0"
    text = format(Decimal(x), "f")
    if "." not in text:
        text += ".0"
    return text


def midpoint_decimal(bits: int) -> str:
    """Exact decimal expansion (plain digits with a decimal point) of the midpoint
    between the finite float ``bits`` and its upper neighbour."""
    x = Fraction(float_of(bits))
    up = bits + 1 if not (bits & 0x8000_0000_0000_0000) else bits - 1
    y = Fraction(float_of(up))
    m = (x + y) / 2
    return fraction_to_decimal(m)


def fraction_to_decimal(value: Fraction) -> str:
    """Exact decimal string for a dyadic rational (no exponent notation)."""
    num, den = value.numerator, value.denominator
    sign = "-" if num < 0 else ""
    num = abs(num)
    shift = den.bit_length() - 1
    assert den == 1 << shift, "not dyadic"
    digits = num * 5 ** shift
    text = str(digits)
    if shift == 0:
        return sign + text + ".0"
    if len(text) <= shift:
        text = "0" * (shift - len(text) + 1) + text
    whole, frac = text[:-shift], text[-shift:]
    frac = frac.rstrip("0") or "0"
    return f"{sign}{whole}.{frac}"


def bump_last_digit(decimal_text: str, delta: int) -> str:
    """Add ``delta`` (+1 or -1) to the last digit of a plain decimal spelling."""
    sign = ""
    if decimal_text.startswith("-"):
        sign, decimal_text = "-", decimal_text[1:]
    whole, _, frac = decimal_text.partition(".")
    places = len(frac)
    combined = int(whole + frac) + delta
    text = str(combined)
    if places == 0:
        return sign + text
    if len(text) <= places:
        text = "0" * (places - len(text) + 1) + text
    return f"{sign}{text[:-places]}.{text[-places:]}"


# ---------------------------------------------------------------------------
# Corpus builders
# ---------------------------------------------------------------------------

KNOWN_LITERALS = [
    "0", "-0", "+0", "0.0", "-0.0", "+0.0", ".0", "-.0", "0.", "-0.", "0e0", "-0e0",
    "0e999999999999", "-0e-999999999999", "0.0000000000000000000000000000000",
    "1", "-1", "+1", "1.0", "1.", ".1", "-.1", "+.1", "1e0", "1E0", "1e+0", "1e-0",
    "0.1", "0.2", "0.3", "0.5", "-0.5", "0.25", "0.125", "3.141592653589793",
    "2.718281828459045", "1e23", "9.999999999999999e22", "1e22", "1e-4", "1e-5",
    "1e15", "1e16", "9007199254740992", "9007199254740993", "9007199254740994",
    "9007199254740995", "9007199254740996", "9007199254740997",
    "2.2250738585072011e-308", "2.2250738585072012e-308", "2.2250738585072013e-308",
    "2.2250738585072014e-308", "2.225073858507201e-308", "2.2250738585072009e-308",
    "1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308",
    "1.79769313486231580793728971405303415079934132710037826936174e308",
    "1.79769313486231580793728971405303415079934132710037826936173e308",
    "4.9406564584124654e-324", "4.9406564584124655e-324", "2.4703282292062327e-324",
    "2.4703282292062328e-324", "1e-323", "1e-324", "1e-325", "1e308", "1e309", "1e-308",
    "1e-310", "1e-320", "2.5e-324", "3e-324", "7.4e-324", "7.5e-324", "1.5e-323",
    "2.225073858507201136057409796709131975934819546351645648023426109724822222021076945516529523908135087914149158913039621106870086438694594645527657207407820621743379988141063267329253552286881372149012981122451451889849057222307285255133155755015914397476397983411801999323962548289017107081850690630666655994938275772572015763062690663332647565300009245888316433037779791869612049497390377829704905051080609940730262937128958950003583799967207254304360284078895771796150945516748243471030702609144621572289880258182545180325707018860872113128079512233426288368622321503775666622503982534335974568884423900265498198385487948292206894721689831099698365846814022854243330660339850886445804001034933970427567186443383770486037861622771738545623065874679014086723327636718750e-308",
    "inf", "-inf", "+inf", "infinity", "-infinity", "+Infinity", "INF", "InFiNiTy",
    "nan", "-nan", "+nan", "NaN", "NAN", "nAn",
]


def build_parse_corpus(rng: random.Random) -> list[str]:
    corpus: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> None:
        if text not in seen:
            seen.add(text)
            corpus.append(text)

    for lit in KNOWN_LITERALS:
        add(lit)

    # Random literals across the whole exponent range, varied digit counts and
    # syntax styles.
    styles = ("plain", "sci", "sciE", "nosign_exp", "plussign", "point_first", "point_last")
    for _ in range(1800):
        ndig = rng.choice([1, 2, 3, 5, 7, 9, 12, 15, 16, 17, 18, 19, 20, 21, 25, 30, 40, 60])
        digits = "".join(rng.choice("0123456789") for _ in range(ndig))
        if set(digits) == {"0"}:
            digits = digits[:-1] + "1"
        exp = rng.randint(-345, 312)
        sign = rng.choice(["", "", "", "-", "+"])
        style = rng.choice(styles)
        if style == "plain":
            body = digits if rng.random() < 0.5 else digits[:1] + "." + digits[1:]
        elif style == "sci":
            body = digits[0] + "." + digits[1:] + "e" + str(exp)
        elif style == "sciE":
            body = digits + "E" + str(exp)
        elif style == "nosign_exp":
            body = digits[:1] + "." + digits[1:] + "e" + ("+" if exp >= 0 else "") + str(exp)
        elif style == "plussign":
            body = digits + "e+" + str(abs(exp))
        elif style == "point_first":
            body = "." + digits
        else:
            body = digits + "."
        add(sign + body)

    # Subnormal region and near-overflow literals.
    for _ in range(400):
        ndig = rng.randint(15, 24)
        digits = str(rng.randint(10 ** (ndig - 1), 10 ** ndig - 1))
        exp = rng.choice([rng.randint(-330, -306), rng.randint(305, 311)])
        sign = rng.choice(["", "-"])
        add(f"{sign}{digits[:1]}.{digits[1:]}e{exp}")

    # Exact midpoints between adjacent floats, and one decimal unit either
    # side of each midpoint.  These are the literals where any rounding slip
    # shows up immediately.
    for _ in range(320):
        kind = rng.random()
        sign = rng.getrandbits(1) << 63
        if kind < 0.25:
            lo = sign | (rng.randint(1, 0x7FE) << 52) | rng.getrandbits(52)
        elif kind < 0.45:
            lo = sign | rng.randint(1, (1 << 52) - 1)            # subnormal/near-subnormal
        elif kind < 0.65:
            lo = sign | (rng.choice([1, 2, 3, rng.randint(4, 0x7FE)]) << 52)  # binade starts
        else:
            lo = sign | (rng.randint(0x7FE, 0x7FE) << 52) | rng.getrandbits(52)  # huge values
        if (lo & 0x7FF0_0000_0000_0000) == 0x7FF0_0000_0000_0000:
            continue
        mid = midpoint_decimal(lo)
        delta = rng.choice([-1, 0, 1, -1, 1])
        lit = bump_last_digit(mid, delta)
        add(lit)
        if delta == 0:
            # exact midpoint written as <integer>e-<scale> (the form both
            # strtod implementations have to handle as digits + exponent)
            body = lit.lstrip("-")
            whole_part, _, frac_part = body.partition(".")
            add(("-" if lit.startswith("-") else "") + (whole_part + frac_part) + "e-" + str(len(frac_part)))

    # Midpoints between powers of two and their neighbours, both sides.
    for k in range(-1074, 1023, 7):
        lo_bits = bits_of(2.0 ** k)
        up = next_up(lo_bits)
        if (up & 0x7FF0_0000_0000_0000) == 0x7FF0_0000_0000_0000:
            continue
        mid = midpoint_decimal(lo_bits)
        for delta in (-1, 0, 1):
            add(bump_last_digit(mid, delta))

    # Long literals: 100..800 significant digits (within the 800-digit cap).
    for _ in range(60):
        ndig = rng.choice([90, 150, 300, 500, 799, 800])
        digits = str(rng.randint(1, 9)) + "".join(rng.choice("0123456789") for _ in range(ndig - 1))
        exp = rng.randint(-330, 300)
        add(f"{rng.choice(['', '-'])}{digits[:1]}.{digits[1:]}e{exp}")

    # Exact underflow and overflow ties written out in full.
    five_1075 = 5 ** 1075
    for delta in (-1, 0, 1):
        add(f"{five_1075 + delta}e-1075")
        add(f"-{five_1075 + delta}e-1075")
    tie_int = ((1 << 54) - 1) << 970
    for delta in (-1, 0, 1):
        add(str(tie_int + delta))
        add("-" + str(tie_int + delta))

    return corpus


def build_format_bits_corpus(rng: random.Random) -> list[int]:
    out: list[int] = []
    seen: set[int] = set()

    def add(bits: int) -> None:
        bits &= 0xFFFF_FFFF_FFFF_FFFF
        if bits not in seen:
            seen.add(bits)
            out.append(bits)

    specials = [
        0, 0x8000_0000_0000_0000, 0x7FF0_0000_0000_0000, 0xFFF0_0000_0000_0000,
        0x7FF8_0000_0000_0000, 0xFFF8_0000_0000_0000, 0x7FF0_0000_0000_0001,
        0x7FFF_FFFF_FFFF_FFFF, 0xFFF0_0000_0000_0001,
        0x0000_0000_0000_0001, 0x0000_0000_0000_0002, 0x0000_0000_0000_0003,
        0x0000_0000_0000_000a, 0x000F_FFFF_FFFF_FFFF, 0x0010_0000_0000_0000,
        0x0010_0000_0000_0001, 0x7FEF_FFFF_FFFF_FFFF, 0x7FF0_0000_0000_0000,
        0x8000_0000_0000_0001, 0x800F_FFFF_FFFF_FFFF, 0xFFEF_FFFF_FFFF_FFFF,
        0x3FF0_0000_0000_0000, 0x3FD9_9999_9999_999A, 0x4009_21FB_5444_2D18,
    ]
    for b in specials:
        add(b)

    # Every power of two, plus both neighbours of many of them (the asymmetric
    # lower-boundary rule lives exactly there).
    for k in range(-1074, 1024):
        b = bits_of(2.0 ** k)
        add(b)
        add(b | 0x8000_0000_0000_0000)
        if k % 3 == 0:
            if (b & 0x7FF0_0000_0000_0000) not in (0, 0x7FF0_0000_0000_0000):
                add(b - 1)
                add((b - 1) | 0x8000_0000_0000_0000)
            if (b & 0x7FF0_0000_0000_0000) != 0x7FF0_0000_0000_0000:
                add(b + 1)
                add((b + 1) | 0x8000_0000_0000_0000)

    # Random patterns of each class.
    for _ in range(1600):
        sign = rng.getrandbits(1) << 63
        cls = rng.random()
        if cls < 0.55:
            add(sign | (rng.randint(1, 0x7FE) << 52) | rng.getrandbits(52))
        elif cls < 0.85:
            add(sign | (rng.randint(0x001, 0x7FE) << 52) | (0xF_FFFF_FFFF_FFFF if rng.random() < 0.2 else rng.getrandbits(52)))
        else:
            add(sign | rng.randint(1, (1 << 52) - 1))
    return out


def build_neighbor_bits(rng: random.Random) -> list[int]:
    out: list[int] = [0, 1, 2, 0x8000_0000_0000_0000, 0x8000_0000_0000_0001,
                      0x000F_FFFF_FFFF_FFFF, 0x0010_0000_0000_0000, 0x0010_0000_0000_0001,
                      0x7FEF_FFFF_FFFF_FFFF, 0x7FF0_0000_0000_0000, 0xFFF0_0000_0000_0000,
                      0xFFEF_FFFF_FFFF_FFFF, 0x3FF0_0000_0000_0000, 0x4000_0000_0000_0000]
    for k in range(-1074, 1023, 5):
        b = bits_of(2.0 ** k)
        out.extend([b, b | 0x8000_0000_0000_0000, b - 1, (b - 1) | 0x8000_0000_0000_0000])
    for _ in range(500):
        sign = rng.getrandbits(1) << 63
        out.append(sign | (rng.randint(0, 0x7FE) << 52) | rng.getrandbits(52))
    # dedupe, drop NaN patterns
    seen: set[int] = set()
    result = []
    for b in out:
        b &= 0xFFFF_FFFF_FFFF_FFFF
        if b in seen:
            continue
        if (b & 0x7FF0_0000_0000_0000) == 0x7FF0_0000_0000_0000 and (b & 0xF_FFFF_FFFF_FFFF):
            continue
        seen.add(b)
        result.append(b)
    return result


def build_fsum_lists(rng: random.Random) -> list[list[int]]:
    lists: list[list[int]] = [
        [bits_of(0.1), bits_of(0.2)],
        [bits_of(0.1)] * 10,
        [bits_of(1e100), bits_of(1.0), bits_of(-1e100)],
        [bits_of(1e308), bits_of(1e308), bits_of(-1e308)],
        [bits_of(1.0), bits_of(2 ** -53), bits_of(2 ** -53)],
        [bits_of(5e-324)] * 3,
        [bits_of(1.0), bits_of(-1.0)],
        [bits_of(2 ** 53), bits_of(1.0), bits_of(0.5)],
        [0x8000_0000_0000_0000],
        [0x8000_0000_0000_0000, 0x8000_0000_0000_0000],
        [bits_of(1.0), 0x8000_0000_0000_0000],
    ]
    for _ in range(400):
        n = rng.choice([2, 3, 4, 5, 8, 16, 32, 64])
        mode = rng.random()
        items: list[float] = []
        for _ in range(n):
            sign = rng.choice([1.0, -1.0])
            if mode < 0.4:
                items.append(sign * rng.uniform(0.0, 1.0))
            elif mode < 0.6:
                items.append(sign * rng.choice([1e-300, 1e-100, 1e-10, 1.0, 1e10, 1e100, 1e300]) * rng.uniform(0.5, 2.0))
            elif mode < 0.8:
                base = rng.randrange(1, 0x7FE)
                sign_bit = 0x8000_0000_0000_0000 if sign < 0 else 0
                items.append(float_of(sign_bit | (base << 52) | rng.getrandbits(52)))
            else:
                # near-cancelling pairs
                v = rng.uniform(-1e6, 1e6)
                items.append(v)
                items.append(-v * (1.0 + rng.uniform(-1e-12, 1e-12)))
        # skip lists whose fsum is not finite; those are covered by unit tests
        try:
            total = math.fsum(items)
        except (ValueError, OverflowError):
            continue
        if math.isnan(total) or math.isinf(total):
            continue
        lists.append([bits_of(x) for x in items])
    return lists


# ---------------------------------------------------------------------------
# Go oracle driver
# ---------------------------------------------------------------------------

def go_version() -> str:
    try:
        return subprocess.run(["go", "version"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def run_go_requests(requests: list[dict]) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "oracle.go")
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(GO_SOURCE)
        payload = "".join(json.dumps(r) + "\n" for r in requests)
        proc = subprocess.run(["go", "run", src], input=payload, capture_output=True, text=True, encoding="utf-8", check=True)
        lines = proc.stdout.splitlines()
    if len(lines) != len(requests):
        raise RuntimeError(f"go oracle returned {len(lines)} lines for {len(requests)} requests")
    return [json.loads(line) for line in lines]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_all(use_go: bool) -> dict[str, dict]:
    rng = random.Random(SEED)
    files: dict[str, dict] = {}

    py_version = f"CPython {sys.version.split()[0]}"
    parse_corpus = build_parse_corpus(rng)
    format_bits = build_format_bits_corpus(rng)
    neighbor_bits = build_neighbor_bits(rng)
    fsum_lists = build_fsum_lists(rng)

    # --- CPython parse ---
    parse_items = []
    for text in parse_corpus:
        x = float(text)
        parse_items.append({"text": text, "bits": hex64(bits_of(x))})
    files["parse_cpython.json"] = {
        "oracle": f"{py_version} float(text)",
        "seed": SEED,
        "items": parse_items,
    }

    # --- CPython format (repr) for finite non-zero values + specials ---
    format_items = []
    for b in format_bits:
        x = float_of(b)
        if math.isnan(x):
            expected = "nan"
        elif math.isinf(x):
            expected = "-inf" if math.copysign(1.0, x) < 0 else "inf"
        else:
            expected = repr(x)
        format_items.append({"bits": hex64(b), "repr": expected})
    files["format_cpython.json"] = {
        "oracle": f"{py_version} repr(float)",
        "seed": SEED,
        "items": format_items,
    }

    # --- CPython exact expansion ---
    exact_items = []
    for b in format_bits:
        x = float_of(b)
        if math.isfinite(x):
            exact_items.append({"bits": hex64(b), "exact": exact_decimal_str(b)})
    files["exact_cpython.json"] = {
        "oracle": f"{py_version} format(Decimal.from_float(x), 'f')",
        "seed": SEED,
        "items": exact_items,
    }

    # --- CPython neighbours and ulp ---
    neighbor_items = []
    for b in neighbor_bits:
        x = float_of(b)
        up = math.nextafter(x, math.inf)
        down = math.nextafter(x, -math.inf)
        entry = {"bits": hex64(b), "next": hex64(bits_of(up)), "prev": hex64(bits_of(down))}
        if math.isfinite(x):
            entry["ulp"] = hex64(bits_of(math.ulp(x)))
        neighbor_items.append(entry)
    files["neighbors_cpython.json"] = {
        "oracle": f"{py_version} math.nextafter / math.ulp",
        "seed": SEED,
        "items": neighbor_items,
    }

    # --- CPython fsum ---
    fsum_items = []
    for lst in fsum_lists:
        values = [float_of(b) for b in lst]
        try:
            total = math.fsum(values)
        except OverflowError:
            continue  # math.fsum refuses intermediate overflow; covered by unit tests
        fsum_items.append({"inputs": [hex64(b) for b in lst], "bits": hex64(bits_of(total))})
    files["fsum_cpython.json"] = {
        "oracle": f"{py_version} math.fsum",
        "seed": SEED,
        "items": fsum_items,
    }

    # --- Go parse + format ---
    gv = go_version() if use_go else ""
    if use_go and gv:
        requests: list[dict] = []
        for text in parse_corpus:
            requests.append({"op": "parse", "text": text})
        go_format_bits = [b for b in format_bits if math.isfinite(float_of(b)) and float_of(b) != 0.0]
        for b in go_format_bits:
            requests.append({"op": "format", "bits": hex64(b)})
        responses = run_go_requests(requests)

        go_parse_items = []
        for text, resp in zip(parse_corpus, responses[: len(parse_corpus)]):
            if resp["ok"]:
                go_parse_items.append({"text": text, "bits": resp["bits"]})
        files["parse_go.json"] = {
            "oracle": f"{gv} strconv.ParseFloat(text, 64)",
            "seed": SEED,
            "items": go_parse_items,
        }
        go_format_items = []
        for b, resp in zip(go_format_bits, responses[len(parse_corpus):]):
            if resp["ok"]:
                go_format_items.append(
                    {"bits": hex64(b), "digits": resp["digits"], "neg": resp["neg"], "exp": resp["exp"]}
                )
        files["format_go.json"] = {
            "oracle": f"{gv} strconv.FormatFloat(x, 'e', -1, 64)",
            "seed": SEED,
            "items": go_format_items,
        }
    return files


def dump_json(name: str, obj: dict) -> str:
    """JSON with one vector per line: readable diffs, still one valid document."""
    lines = ["{"]
    meta_keys = [k for k in sorted(obj) if k != "items"]
    for key in meta_keys:
        lines.append(f"  {json.dumps(key)}: {json.dumps(obj[key], ensure_ascii=True)},")
    lines.append('  "items": [')
    items = obj["items"]
    for i, item in enumerate(items):
        comma = "," if i < len(items) - 1 else ""
        lines.append("    " + json.dumps(item, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + comma)
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-go", action="store_true", help="skip Go oracle vectors (CPython only)")
    parser.add_argument("--check", action="store_true", help="do not write; fail if files on disk differ")
    args = parser.parse_args(argv)

    files = build_all(use_go=not args.no_go)
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    status = 0
    for name, obj in sorted(files.items()):
        path = os.path.join(OUT_DIR, name)
        text = dump_json(name, obj)
        if args.check:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    on_disk = f.read()
            except OSError:
                on_disk = None
            state = "same" if on_disk == text else "DIFFERS"
            if on_disk != text:
                status = 1
            print(f"{state:8} {name}: {len(obj['items'])} items, {len(text):,} bytes")
        else:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"wrote    {name}: {len(obj['items'])} items, {len(text):,} bytes ({obj['oracle']})")
    return status


if __name__ == "__main__":
    sys.exit(main())
