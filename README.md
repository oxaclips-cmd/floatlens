# floatlens

> **Status: pre-kickoff skeleton (planning artifact).** No implementation exists yet; nothing below is a claim until its test is committed. Build window: 2026-12-18 18:00 UTC → 2026-12-21 18:00 UTC.

**Lane:** Precision (solo, Code Olympics Winter 2026)

A from-scratch, big-integer-only IEEE 754 binary64 toolkit:

- **parse** — decimal text → the exact nearest binary64 (ties-to-even), no `float()` and no `Decimal` used for rounding
- **format** — binary64 → the shortest decimal string that round-trips to the same 64 bits (Burger–Dybvig / Dragon4)
- **exact** — the exact decimal expansion of any finite binary64
- **bits** — sign / exponent / mantissa / hex float / classification
- **prev / next / ulp** — neighbours and ULP distance
- **sum** — exact sum of binary64s, correctly rounded, and why `0.1 + 0.2 ≠ 0.3`

## How to run (TODO at kickoff)

```sh
# product (Python 3.11+, stdlib only)
python -m floatlens parse 0.1
python -m floatlens format 0x3fb999999999999a
python -m floatlens exact 0.1
python -m floatlens sum 0.1 0.2
python -m floatlens selftest

# the one test command (Precision lane requirement)
python run_tests.py
```

## Discipline: Precision

- Correctness is defined against IEEE 754 round-to-nearest-ties-to-even, not against "looks right".
- Correctness is checked against independent oracles: CPython `float()` / `repr()` / `Decimal.from_float` / `math.nextafter` / `math.fsum`, and Go `strconv` vectors frozen into `tests/vectors/`.
- Hostile input is a first-class suite (`tests/test_hostile.py`): see the named list below.

### Edge cases covered (each row → test name; fill in as tests land)

| Case | Test |
|---|---|
| empty / whitespace input | TODO |
| `1e999999999` → inf, `1e-999999999` → 0.0 in O(len) time | TODO |
| 10,000-digit literal | TODO |
| subnormals, `5e-324`, `1e-323`, `1e-324` | TODO |
| underflow tie at `2^-1075` (both sides) | TODO |
| overflow tie at `2^1024 − 2^970` (both sides) | TODO |
| midpoint ties-to-even (`9007199254740993`, `9007199254740995`, `1 + 2^-53`) | TODO |
| `-0`, `-0.0`, `+0` | TODO |
| `nan`, `-nan`, `inf`, `-infinity`, `infinity` | TODO |
| hex floats, unicode digits, underscores, `1e`, `.e1`, `.`, `1.2.3` rejected | TODO |
| `1e23` vs `9.999999999999999e22` → same bits, shortest `1e23` | TODO |
| largest subnormal / smallest normal midpoint | TODO |
| `2^53` family | TODO |
| random 64-bit round-trip `parse(format(x)) == x` | TODO |

### Known limits (honest list; keep current)

- Decimal grammar is strict and documented; it intentionally rejects some syntax CPython's `float()` accepts (leading/trailing whitespace, `_` separators) — divergence list in README at kickoff.
- No `nan(payload)` parsing; no hex-float *input*; no float32/float128.
- Shortest formatting follows CPython `repr` notation conventions.
- Big-int algorithms only; performance is not the goal.
- `sum` is exact for binary64 inputs only.

## Main decisions (decision log lives in PLAN.md)

- Pure `int` big-integer math for both rounding directions; no floating-point arithmetic in the product path.
- Oracles are independent implementations, never the same code twice.
- Frozen vectors are checked in so the test command needs no Go toolchain.

## How AI tools were used

TODO at kickoff (disclose honestly; every part of the code must be explainable by the author).

## Rubric map

| Criterion | Where |
|---|---|
| Functionality (30) | CLI subcommands, `--json`, exit codes, `selftest` |
| Discipline Mastery (30) | oracle tests, hostile suite, property fuzz, Limits |
| Code Quality (20) | pure functions over `int`, one algorithm per module, typed, documented |
| Innovation (20) | hand-built Dragon4 + midpoint rounding verified against three oracles |

## License

TODO at kickoff.
