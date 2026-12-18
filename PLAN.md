# floatlens — build plan (planning artifact only; no project code before 2026-12-18 18:00 UTC)

Lane: **Precision** (solo). "One team, one lane, one project."
Build window: Fri 2026-12-18 18:00 UTC → Mon 2026-12-21 18:00 UTC (72 h).
Submission form: https://tally.so/r/YjOzrd · Event: https://codeolympics.com/winter-2026/brief/

## 1. What floatlens is

A from-scratch, big-integer-only, correctly rounded **IEEE 754 binary64** toolkit.

- `parse`: decimal text → the *exact* nearest binary64 (ties-to-even), no `float()`, no `Decimal` arithmetic for rounding — only Python `int` for the big-int math.
- `format`: binary64 → the *shortest* decimal string that round-trips back to the same 64 bits (Burger–Dybvig / Dragon4).
- `exact`: the exact decimal expansion of a binary64 (every finite binary64 is a dyadic rational, so it has a finite decimal expansion; e.g. `0.1` → `0.1000000000000000055511151231257827021181583404541015625`).
- `bits`: sign / exponent / mantissa breakdown, hex float (`float.hex`-style `0x1.999999999999ap-4`), classification (zero / subnormal / normal / inf / nan).
- `neighbors`: previous / next representable float, ULP distance between two floats, ULP of a float.
- `sum`: exact sum of a list of binary64s and the correctly rounded result — the `0.1 + 0.2 ≠ 0.3` explainer.
- CLI with human output and `--json`, stable exit codes, `--selftest`.

One-sentence pitch: *"Show me exactly what the machine stores, and prove the conversion is correctly rounded."*

## 2. Why this wins on the rubric

| Criterion | Weight | How floatlens scores |
|---|---|---|
| Functionality | 30 | Real developer question ("why is 0.1+0.2 not 0.3, and what does the parser actually do with my literal?"); works on every input; `--json` for machines. |
| Discipline Mastery | 30 | Precision = correctness under hostile input + test coverage. Independent oracles (CPython `float()`/`repr()`/`Decimal`, Go `strconv`, random-bit-pattern round-trip), hostile-input corpus, named covered cases, honest Limits. |
| Code Quality | 20 | Pure functions over `int`; one algorithm per module; no globals; typed; docstrings; small functions; every claim in README maps to a test. |
| Innovation | 20 | Hand-built Dragon4 + big-int midpoint rounding, verified against three independent oracles; `sum` mode turns a float gotcha into an exact theorem. |

Winning pattern borrowed from past winners (zql, SENTINEL, Gambit): constraint as architecture, independent oracles, adversarial sweeps, honest Limits, falsifiable claims with commands and captured output, zero-install one-command path.

## 3. Architecture (Python 3.11+; stdlib only for the product; pytest allowed for tests)

```
floatlens/
  __init__.py        public API re-exports
  decimal_parse.py   text -> float bits (big-int midpoint, ties-to-even)
  dragon4.py         bits -> shortest round-trip decimal digits
  exact.py           bits -> exact decimal expansion, breakdown, hex, classification
  ulp.py             prev/next, ULP, ULP distance, ordered-int mapping
  exactsum.py        exact sum of binary64s + correctly rounded sum
  cli.py             argparse CLI, --json, exit codes
  __main__.py        python -m floatlens
tests/
  test_parse_*.py, test_format_*.py, test_exact.py, test_ulp.py, test_sum.py, test_cli.py
  test_hostile.py    the hostile-input corpus (see §6)
  test_oracle_fuzz.py  randomized differential tests vs oracles (seeded, reproducible)
  test_roundtrip_bits.py  random 64-bit patterns: parse(format(x)) == x bit-for-bit
  vectors/           frozen oracle vectors generated at build time (so CI needs no Go)
tools/
  gen_vectors.py     builds vectors/ from CPython (+ optional Go strconv) — dev-only
run_tests.py         ONE command: `python run_tests.py` (runs pytest if present, else unittest)
README.md
PLAN.md (this file, dev diary / decision log)
```

No project code exists yet. At kickoff: `git init`, first commit = README + PLAN, then module by module, committing after each green test.

## 4. Algorithms (the exact math)

### 4.1 decimal → binary64 (`decimal_parse.py`)
1. Lexer (strict, documented grammar): optional sign; `inf`/`infinity`/`nan` (case-insensitive); digits with optional `.` and optional exponent `e±digits`. Reject empty, whitespace-only, unicode digits, underscores, hex, trailing junk, bare `.`/`e`. Leading/trailing whitespace: decide and document (proposal: reject, exit code 2; document divergence from CPython's lenient `float()`).
2. Normalize to `(sign, D, E)` with value `(-1)^sign · D · 10^E`, `D` a non-negative big int (trailing zeros stripped; `D == 0` → signed zero).
3. Fast paths (optional, only after correctness is proven): exact small-int, Clinger. Correctness path always available.
4. Big-int midpoint rounding:
   - Let `b = D.bit_length()`, estimate `k ≈ b + E·log2(10)`; scale `D·10^E` into `[2^52, 2^53)` (normal) or the subnormal grid (step `2^-1074`).
   - Compare the exact value `D·10^E` with the midpoint `(2q+1)·2^(k-53)` by cross-multiplying: for `E ≥ 0` compare `D·10^E·2^(53-k)` vs `(2q+1)`; for `E < 0` compare `D·5^E` vs `(2q+1)·2^(53-k-E)` — all integers, no floats, no rounding.
   - Tie → choose even mantissa. Subnormal path uses fixed exponent `-1074`; overflow threshold `2^1024 − 2^970` (probe: exact tie → `inf`); underflow tie `2^-1075` (probe: `2.470328229206232720882843964341106861825e-324` → `0.0`, `...826e-324` → `5e-324`).
   - `-0` preserved from sign.
5. Output: 64-bit pattern (`struct.pack`/`unpack` only to *hold* the result — the bits are computed by int math).

### 4.2 binary64 → shortest decimal (`dragon4.py`)
Burger–Dybvig / Dragon4 interval method with big ints:
- Decode bits → `f`, `e`; boundaries `r/S` with `m+`, `m-`; special lower-boundary rule when mantissa is a power of two and not the smallest normal (gap below is half the gap above).
- Scale by `10^k` (`k = ceil(log10(v))` estimate, then adjust with exact comparisons), emit digits one at a time by long division of the remainder; stop when `(r + m+) < S` (low) or `(r + m+) ≥ S` (high) — with the `low`/`high` flags; final digit `+1` when both low and high hold and remainder is past half.
- Subnormals: fixed `e = −1074`, no power-of-two shortcut; smallest subnormal `5e-324`, `1e-323`, etc.
- Rendering: Python-`repr`-style rules (fixed notation for `1e-4 ≤ |x| < 1e16`, else scientific `d.ddde±XX`; at least one digit after `.`; `-0.0`). Documented as "matches CPython `repr` formatting conventions" and tested against it.
- Non-finite: `nan`, `inf`, `-inf`; `-0.0` → `-0.0`.

### 4.3 exact, bits, neighbors, ULP, sum
- `exact`: for `m·2^e`: if `e ≥ 0`, integer `m << e`; else `m·5^(-e)` with decimal point `-e` places. 5^1074 is ~751 digits — trivial for Python ints. No `Decimal` used in product code.
- `bits`: `sign`, `exponent` (biased and unbiased), `mantissa`, `hex` (`0x1.999999999999ap-4`, `0x0.0000000000001p-1022`, `inf`, `nan`), `class`.
- `ulp.py`: map bits to a monotone integer (sign-magnitude → ordered index); `next(x)` = index ± 1; `ulp(x)` = `2^(max(e,-1022) − 52)` for finite non-zero, `2^-1074` for zero (document convention); `ulp_distance(a, b)` = `|idx(a) − idx(b)|` (signs handled; NaN → error).
- `sum`: exact rational sum via common denominator `2^emin` (all binary64 are multiples of `2^-1074`), integer add, then correctly round to binary64 with ties-to-even (reuse the midpoint rounder on `N·2^-1074`). Report: exact decimal sum, rounded float, and whether `fl(a)+fl(b)` differs from the correctly rounded sum. For `[0.1, 0.2]`: exact `0.3000000000000000166533453694`, rounded `0.3000000000000000444089209850062616169452667236328125` = `0.30000000000000004`, ≠ `0.3`.

## 5. CLI contract (draft — freeze at kickoff)

```
python -m floatlens parse   "0.1"            # decimal -> bits + hex + shortest repr
python -m floatlens format  0x3fb999999999999a   # bits (hex or decimal) -> shortest repr
python -m floatlens exact   0.1              # exact decimal expansion
python -m floatlens bits    0.1              # sign/exponent/mantissa/class/hex
python -m floatlens prev    1.0              # previous representable float
python -m floatlens next    1.0
python -m floatlens ulp     1.0 1.0000000000000002
python -m floatlens sum     0.1 0.2          # exact sum + correctly rounded sum
python -m floatlens selftest
```
- `--json` on every subcommand → single JSON object on stdout, stable keys, sorted.
- Exit codes: `0` ok; `1` usage/internal; `2` rejected input (malformed / out of grammar); `3` not finite where finite required (e.g. `ulp nan`). Documented in README table and tested.
- Accepts input from argv or stdin (`-`), one item per line for batch mode.
- No traceback ever reaches the user: errors → one-line diagnostic on stderr + exit code.

## 6. Hostile-input corpus (named cases; each gets a test)

Empty/whitespace; `1e999999999` (→ inf, must be O(len) not O(exponent)); `1e-999999999` (→ 0.0); 10,000-digit literals (incl. leading zeros and digits beyond the rounding point); subnormals; exact underflow tie `2^-1075` both sides; overflow tie `2^1024 − 2^970` both sides; midpoint ties-to-even (`9007199254740993`, `9007199254740995`, `1 + 2^-53`); `-0`, `-0.0`, `+0`; `nan`, `NaN`, `-nan`, `inf`, `-infinity`; hex floats (`0x1p3`, `0x10`); unicode digits (`١`, `１`); underscores (`1_000`); `1e`, `.e1`, `e1`, `1.`, `.5`, `1.2.3`, `+`, `-`; leading zeros (`0001.5`); 17-digit vs 800-digit mantissas; `1e23` vs `9.999999999999999e22` (same bits, shortest is `1e23`); largest subnormal / smallest normal midpoint (`2.2250738585072011e-308` vs `...12e-308`); `2^53` family; `DBL_MAX`; min subnormal `5e-324`; `1e-323`; `1e-324`; negative values everywhere.

## 7. Test strategy (Precision = the product)

One command: `python run_tests.py` (or `python -m pytest -q`). From a clean checkout with only Python 3.11+.

1. **Unit tests** per module (hand-computed vectors with exact expected bits).
2. **Oracle differential tests** (seeded, reproducible): CPython `float(s)` vs `parse(s)` for a large corpus (boundaries, random decimal strings, random 17/18/19-digit mantissas, random exponents ±400); `repr(x)` vs `format(x)` for random 64-bit patterns and all boundaries; `Decimal.from_float(x)` vs `exact(x)`; `math.nextafter`/`math.ulp` vs `prev/next/ulp`; `math.fsum` vs `sum`.
3. **Property tests**: for 100k random finite bit patterns, `parse(format(x)) == x` bit-for-bit (including sign of zero); `format` output is shortest (no shorter string in the same decimal interval parses to `x`).
4. **Frozen vectors**: `tests/vectors/*.json` generated at build time from CPython and (if available) Go `strconv.ParseFloat`/`FormatFloat` — independent second implementation; checked in so judges' run needs no Go.
5. **Hostile-input suite** (§6) and CLI tests (subprocess: exit codes, `--json` shape, no tracebacks).
6. **Mutation sanity**: at least one test per branch (tie-to-even both ways, subnormal boundary, overflow, underflow, negative zero).

Limits section in README must disclose: decimal grammar accepted (and divergence from CPython leniency), no `nan(payload)` parsing, no hex-float *input* parsing, shortest formatting matches CPython conventions, performance is not the goal (big-int only; no Eisel-Lemire fast path unless time allows), no float32/float128, `sum` is exact for binary64 inputs only.

## 8. 72-hour schedule (kickoff 18:00 UTC Fri)

| Block | UTC | Work |
|---|---|---|
| 0 | Fri 18:00–18:45 | `git init`, README+PLAN commit, module skeletons, test runner; push to GitHub (public). |
| 1 | Fri 18:45–22:00 | `decimal_parse.py` + unit + oracle tests (core value). |
| 2 | Fri 22:00–Sat 01:00 | `dragon4.py` + unit + oracle tests. |
| 3 | Sat 09:00–12:00 | `exact.py`, `ulp.py`, `exactsum.py` + tests. |
| 4 | Sat 12:00–15:00 | CLI, `--json`, exit codes, selftest + subprocess tests. |
| 5 | Sat 15:00–19:00 | Hostile corpus, property fuzz, frozen vectors (CPython + Go). |
| 6 | Sun 09:00–13:00 | Hardening: fix anything found by fuzz; mutation sanity; performance sanity on 10k-digit input. |
| 7 | Sun 13:00–17:00 | README polish: rubric map, falsifiable claims with captured output, Limits, AI-use statement, how-to-run. |
| 8 | Mon 09:00–13:00 | Fresh-clone verification (copy repo to temp dir, run one command, run CLI examples), final commits. |
| 9 | Mon 13:00–17:00 | Submit Tally form; public-repo check; buffer. Deadline Mon 18:00 UTC. |

## 9. Submission checklist

- [ ] Public GitHub repo, public until ≥ 8 Jan 2027
- [ ] README: discipline (Precision), one-command test command, how to run, main decisions, AI tools used, Limits, rubric map
- [ ] Commit history shows the build (commit after each green step; no single dump)
- [ ] No secrets committed
- [ ] Fresh clone works from README (verify in a temp dir)
- [ ] "One way to see it": `python -m floatlens selftest` + short recorded demo / live link if time
- [ ] Tally submission with name + registered email

## 10. Risk register

| Risk | Mitigation |
|---|---|
| Dragon4 boundary bug (power-of-two lower boundary) | Oracle fuzz over all powers of two + neighbors; known-tricky vectors (`1e23`, `5e-324`, `2.2250738585072014e-308`). |
| Subnormal rounding off-by-one | Dedicated subnormal grid tests + underflow tie vectors both sides. |
| Huge-exponent DoS (`1e999999999`) | Clamp exponent before any `10**E` computation; early overflow/underflow return. |
| Huge-digit input slow | Only first ~800 significant digits matter; truncate with sticky digit (documented) after correctness tests prove it. |
| CPython oracle differs on lenient syntax | Grammar is explicitly documented; oracle comparison only over the documented grammar; divergence cases listed. |
| Time | Core (parse+format) by Saturday morning; features are additive; tests always green before commit. |
