"""Frozen oracle vectors: two independent oracles, no Go toolchain needed to run.

``tests/vectors/*.json`` are checked in.  They were produced by
``tools/gen_vectors.py`` (development only) from:

* CPython 3.13.5: ``float()``, ``repr()``, ``Decimal.from_float``,
  ``math.nextafter``, ``math.ulp``, ``math.fsum``;
* Go 1.26.5: ``strconv.ParseFloat`` and ``strconv.FormatFloat(..., -1, 64)``,
  an implementation written independently, in another language.

Naming in the files: ``bits`` is ``0x`` + 16 hex digits.  For the Go format
vectors ``neg``, ``digits`` and ``exp`` mean ``(-1)**neg * d0.d1d2...d(n-1)
* 10**exp`` (digits with no trailing zero), which is exactly what
``strconv.FormatFloat(f, 'e', -1, 64)`` returns before its own notation
choice.  Two divergences from the oracles are pinned explicitly in the tests
below rather than hidden: NaN payload bits (Go returns ``...0001``, CPython
and floatlens return the canonical quiet NaN), and the sign of zero when
stepping across zero (floatlens maps ``-0.0`` and ``+0.0`` to one point on
its ordered line, see README "Conventions").
"""
from __future__ import annotations

import json
import os
import unittest

from tests.support import ROOT

from floatlens import (
    bits_of,
    exact_decimal,
    exact_sum,
    format_bits,
    float_of,
    next_float,
    parse_bits,
    prev_float,
    shortest_digits,
    ulp,
)
from floatlens.bits import is_nan_bits

VECTOR_DIR = os.path.join(ROOT, "tests", "vectors")
_CACHE: dict[str, dict] = {}


def load(name: str) -> dict:
    if name not in _CACHE:
        path = os.path.join(VECTOR_DIR, name)
        with open(path, "r", encoding="utf-8") as f:
            _CACHE[name] = json.load(f)
    return _CACHE[name]


def _int(text: str) -> int:
    return int(text, 0)


class TestVectorFilesArePresent(unittest.TestCase):
    def test_all_seven_vector_files_exist_and_parse(self):
        for name in (
            "parse_cpython.json",
            "parse_go.json",
            "format_cpython.json",
            "format_go.json",
            "exact_cpython.json",
            "neighbors_cpython.json",
            "fsum_cpython.json",
        ):
            with self.subTest(file=name):
                data = load(name)
                self.assertGreater(len(data["items"]), 1000 if name != "fsum_cpython.json" else 100)
                self.assertIn("oracle", data)
                self.assertEqual(data["seed"], 20261219)


class TestParseVectors(unittest.TestCase):
    def test_cpython_parse_vectors(self):
        items = load("parse_cpython.json")["items"]
        self.assertGreater(len(items), 3000)
        for item in items:
            text = item["text"]
            with self.subTest(text=text[:60]):
                self.assertEqual(f"0x{parse_bits(text):016x}", item["bits"])

    def test_go_parse_vectors(self):
        items = load("parse_go.json")["items"]
        self.assertGreater(len(items), 3000)
        for item in items:
            text = item["text"]
            want = _int(item["bits"])
            with self.subTest(text=text[:60]):
                got = parse_bits(text)
                if is_nan_bits(want):
                    # Go's ParseFloat returns 0x7ff8000000000001 for NaN,
                    # CPython's float() and floatlens return the canonical
                    # 0x7ff8000000000000 (quiet NaN, empty payload).  The
                    # payload is unspecified by IEEE 754, so require a quiet
                    # NaN with the same sign, not specific payload bits.
                    self.assertTrue(is_nan_bits(got))
                    self.assertEqual(got >> 63, want >> 63)
                else:
                    self.assertEqual(f"0x{got:016x}", item["bits"])

    def test_both_oracles_agree_on_the_shared_corpus(self):
        # Whenever two independent implementations of strtod agree, that is a
        # very strong oracle; check the frozen files really do agree.
        py = {i["text"]: i["bits"] for i in load("parse_cpython.json")["items"]}
        go = {i["text"]: i["bits"] for i in load("parse_go.json")["items"]}
        shared = set(py) & set(go)
        self.assertGreater(len(shared), 3000)
        disagreements = [
            t for t in shared if py[t] != go[t] and not (is_nan_bits(_int(py[t])) and is_nan_bits(_int(go[t])))
        ]
        self.assertEqual(disagreements, [])
        # Only signed NaN is refused by Go's ParseFloat (spelling list).
        self.assertLessEqual(set(py) - set(go), {"-nan", "+nan"})
        # And the only shared-corpus bit differences are NaN payloads.
        nan_only = [t for t in shared if py[t] != go[t]]
        self.assertTrue(all("nan" in t.lower() for t in nan_only))


class TestFormatVectors(unittest.TestCase):
    def test_cpython_repr_vectors(self):
        items = load("format_cpython.json")["items"]
        self.assertGreater(len(items), 8000)
        for item in items:
            b = _int(item["bits"])
            with self.subTest(bits=item["bits"]):
                self.assertEqual(format_bits(b), item["repr"])

    def test_go_format_vectors_agree_on_digits_and_exponent(self):
        items = load("format_go.json")["items"]
        self.assertGreater(len(items), 8000)
        for item in items:
            b = _int(item["bits"])
            with self.subTest(bits=item["bits"]):
                digits, k = shortest_digits(b)
                self.assertEqual("".join(map(str, digits)), item["digits"])
                self.assertEqual(k - 1, item["exp"])
                self.assertEqual(bool(item["neg"]), b >> 63 == 1)


class TestExactVectors(unittest.TestCase):
    def test_decimal_from_float_vectors(self):
        items = load("exact_cpython.json")["items"]
        self.assertGreater(len(items), 8000)
        for item in items:
            x = float_of(_int(item["bits"]))
            with self.subTest(bits=item["bits"]):
                self.assertEqual(exact_decimal(x), item["exact"])


class TestNeighborVectors(unittest.TestCase):
    def test_nextafter_and_ulp_vectors(self):
        items = load("neighbors_cpython.json")["items"]
        self.assertGreater(len(items), 2000)
        zero_crossings = []
        for item in items:
            b = _int(item["bits"])
            x = float_of(b)
            want_next = _int(item["next"])
            want_prev = _int(item["prev"])
            got_next = bits_of(next_float(x))
            got_prev = bits_of(prev_float(x))
            with self.subTest(bits=item["bits"]):
                # Documented divergence: floatlens collapses -0.0 and +0.0
                # onto one point (+0.0) of its ordered index, so walking up
                # from -5e-324 lands on +0.0 (0x0000000000000000).  C and
                # CPython's nextafter keep the sign: -0.0.
                if got_next != want_next:
                    zero_crossings.append((item["bits"], item["next"], f"0x{got_next:016x}"))
                    self.assertEqual(got_next, 0)
                    self.assertEqual(want_next, 0x8000000000000000)
                else:
                    self.assertEqual(got_next, want_next)
                self.assertEqual(got_prev, want_prev)
                if "ulp" in item:
                    self.assertEqual(f"0x{bits_of(ulp(x)):016x}", item["ulp"])
                else:
                    self.assertNotIn("ulp", item)  # inf has no ulp; nan excluded from corpus
        # The only divergence in the whole neighbour corpus is the single
        # signed-zero crossing from -5e-324.
        self.assertEqual(zero_crossings, [("0x8000000000000001", "0x8000000000000000", "0x0000000000000000")])


class TestFsumVectors(unittest.TestCase):
    def test_fsum_vectors(self):
        items = load("fsum_cpython.json")["items"]
        self.assertGreater(len(items), 300)
        for item in items:
            values = [float_of(_int(h)) for h in item["inputs"]]
            with self.subTest(inputs=item["inputs"][:3]):
                self.assertEqual(exact_sum(values).rounded_bits, item["bits"])


if __name__ == "__main__":
    unittest.main()
