# floatlens

**Lane:** Precision (solo, Code Olympics Winter 2026)

> Show me exactly what the machine stores, and prove the conversion is correctly rounded.

A from-scratch, big-integer-only IEEE 754 binary64 toolkit in Python. Every number
the machine stores is pinned down exactly: its 64 bits, its shortest round-trip
decimal, its full exact decimal value, its neighbours, and the exact sum of a
list of floats. No `float()` and no `Decimal` are used to make any rounding
decision.

```
$ python -m floatlens parse 0.1
0.1  ->  0x3fb999999999999a  0x1.999999999999ap-4  repr 0.1

$ python -m floatlens sum 0.1 0.2 0.3
exact    0.6000000000000000055511151231257827021181583404541015625
rounded  0.6  (0x3fe3333333333333)
naive    0.6000000000000001
naive == rounded: False
```

### One way to see it

[`docs/demo.mp4`](docs/demo.mp4) is an 80-second terminal recording of a real
session (every command is run for real and every line is its captured output):
a title card, then `selftest` with the long exact expansions wrapped in full,
every subcommand in turn (`--help`, `parse` through the overflow midpoint,
`format`, `exact`, `bits`, `next`, `ulp`, `sum`, `info`), the two non-zero error
exits, and three test runs (`-k selftest`, `-k TestKnownSums`, and the full
suite, which is shown truncated because it takes about 80 seconds). It is a
convenience only — the README and the one command below are the primary way to
see the project.

## What it does

| Command | What it answers |
|---|---|
| `parse` | What binary64 does this decimal literal become? Correctly rounded (nearest, ties to even), subnormals and overflow included. |
| `format` | What is the shortest decimal that round-trips to this 64-bit pattern? (Burger–Dybvig / Dragon4.) |
| `exact` | What is the exact decimal expansion of this finite binary64? |
| `bits` | Sign, class, biased/unbiased exponent, mantissa, hex float. |
| `info` | All of the above in one JSON breakdown. |
| `next` / `prev` | The adjacent binary64 value, and its bit pattern. |
| `ulp` | The ULP of one value, or the signed ULP distance between two values. |
| `sum` | The exact sum of binary64 inputs, its correctly rounded result, naive left-to-right addition, and whether the two agree. |
| `selftest` | 16 falsifiable checks; prints each one's got/want and `selftest: OK`. |

## How to run

Requirements: **Python 3.11 or newer, standard library only.** No install step,
no third-party packages, no Go toolchain, no build. Run everything from the
repository root.

### Product

```sh
python -m floatlens --help
python -m floatlens selftest
python -m floatlens parse 0.1
python -m floatlens format 0x3fb999999999999a
python -m floatlens exact 0.1
python -m floatlens bits -5e-324
python -m floatlens info 1e23
python -m floatlens next 1.0
python -m floatlens prev 1.0
python -m floatlens ulp 1.0
python -m floatlens ulp 1.0 1.0000000000000002
python -m floatlens sum 0.1 0.2 0.3
```

Real output from this repository (Windows, Python 3.13.5, `PYTHONIOENCODING=utf-8`):

```
$ python -m floatlens parse 0.1
0.1  ->  0x3fb999999999999a  0x1.999999999999ap-4  repr 0.1

$ python -m floatlens parse 1e23
1e23  ->  0x44b52d02c7e14af6  0x1.52d02c7e14af6p+76  repr 1e+23

$ python -m floatlens parse 9007199254740993
9007199254740993  ->  0x4340000000000000  0x1.0000000000000p+53  repr 9007199254740992.0

$ python -m floatlens parse 1e400
1e400  ->  0x7ff0000000000000  inf  repr inf

$ python -m floatlens format 0x3fb999999999999a
0x3fb999999999999a  ->  0.1

$ python -m floatlens exact 0.1
0.1  ->  0.1000000000000000055511151231257827021181583404541015625

$ python -m floatlens bits -5e-324
0x8000000000000001  class=subnormal sign=1 biased_exponent=0 exponent=-1022 mantissa=1 (0x0000000000001) hex_float=-0x0.0000000000001p-1022

$ python -m floatlens info 1e23
{
  "biased_exponent": 1099,
  "bits": "0x44b52d02c7e14af6",
  "class": "normal",
  "exact": "99999999999999991611392.0",
  "exponent": 76,
  "fraction_hex": "0x52d02c7e14af6",
  "hex_float": "0x1.52d02c7e14af6p+76",
  "mantissa": 1456864850168566,
  "shortest": "1e+23",
  "sign": 0
}

$ python -m floatlens next 1.0
1.0  next  ->  1.0000000000000002  (0x3ff0000000000001)

$ python -m floatlens prev 1.0
1.0  prev  ->  0.9999999999999999  (0x3fefffffffffffff)

$ python -m floatlens ulp 1.0
ulp(1.0) = 2.220446049250313e-16  (0x3cb0000000000000)

$ python -m floatlens ulp 1.0 1.0000000000000002
ulp_distance(1.0, 1.0000000000000002) = 1

$ python -m floatlens sum 0.1 0.2 0.3
exact    0.6000000000000000055511151231257827021181583404541015625
rounded  0.6  (0x3fe3333333333333)
naive    0.6000000000000001
naive == rounded: False
```

Options common to the value commands: `--json` prints JSON on stdout (one object
for one value, a list for several). `-f FILE` reads one value per line from a
file, `-f -` from stdin. Input is read as bytes and decoded as strict UTF-8
whatever the locale says; only `\n`, `\r\n` and a lone `\r` end a line (the
other Unicode line separators — VT, FF, FS, GS, RS, NEL, LS, PS — stay inside
the line and are rejected as part of the literal). A final line terminator ends
the last line; an empty file has no values; a blank line anywhere else is an
empty literal and is rejected. `exact`, `info`, `next`, `prev`, `ulp` accept
`--bits` to take raw 64-bit patterns (`0x3ff0000000000000` or decimal, with
optional surrounding ASCII space/tab/CR/LF only) instead of decimal literals;
`bits` uses `--as-bits`; `sum` uses `--raw` and `--allow-empty`.

Options and values may be given in any order, so `parse 1 --json 2` parses both
`1` and `2` (the JSON output is a list) and `-f FILE` works before, between or
after values. `--` ends the option list: everything after it is a literal value,
never an option, so `parse -- 1 --json` rejects `--json` as a literal (exit 2)
and `parse --json -- 1 -2` parses `1` and `-2`. It may also come after values
(`parse --json 1 -- 2` parses both; a second `--` is then an ordinary literal).
Unknown or misspelled options
(`--bogus`, `--jso`), options that do not belong to the command (`parse --raw`),
and an option missing its argument (`-f` at the end) are still usage errors
(exit 2), wherever they appear.

```
$ python -m floatlens parse 0.1 --json
{"bits": "0x3fb999999999999a", "hex_float": "0x1.999999999999ap-4", "input": "0.1", "shortest": "0.1"}

$ python -m floatlens sum 0.1 0.2 --json
{"exact": "0.3000000000000000166533453693773481063544750213623046875", "inputs": ["0.1", "0.2"], "matches_naive": true, "naive": "0.30000000000000004", "overflow": false, "rounded": "0.30000000000000004", "rounded_bits": "0x3fd3333333333334"}

$ printf '0.1\n0.2\n' | python -m floatlens sum -f -
exact    0.3000000000000000166533453693773481063544750213623046875
rounded  0.30000000000000004  (0x3fd3333333333334)
naive    0.30000000000000004
naive == rounded: True
```

### Exit codes

| Code | Meaning | Example |
|---|---|---|
| 0 | success | any well-formed command |
| 1 | internal error (a bug; reported without a traceback), or output that could not be written because the device filled up (ENOSPC, EFBIG, EDQUOT) | `floatlens: cannot write output: No space left on device` |
| 2 | rejected input or bad usage | `parse oops` → `floatlens: rejected input: not a decimal literal: 'oops'` |
| 3 | an operation that needs a finite value was given inf/nan | `next nan` → `floatlens: not finite: NaN has no next value` |

Diagnostics go to stderr as one line, never a traceback; `--json` never mixes
diagnostics into stdout. If stderr is closed or `sys.stderr` is `None` the
diagnostic is dropped — stdout is never used as a fallback — and the exit code
is still 2 or 3. Diagnostic text is escaped to ASCII, so no code page or
`PYTHONIOENCODING` setting turns it into an encoding error. If stdout's reader
closes the pipe early (`… | head -1`, `… | true`), the remaining output is
discarded and the exit status is **0**, never 120 with `Exception ignored on
flushing sys.stdout` — including for `--help` and for a stdout that is closed
outright. A full disk or file-size limit is not a reader going away: output
was lost, so it exits 1 with one `floatlens: cannot write output: …` line on
stderr and no exit-time flush noise. A missing, unreadable or directory path
given to `-f`, and a read error on an open file, are usage errors (exit 2),
never "internal error". The `-f` file is opened only when the input is
actually read, so a usage error found while parsing arguments (an unknown
option, an abbreviated option such as `--jso`, an option missing its
argument) exits 2 without ever opening the file or leaking the stream. Option
names are matched exactly (`--jso` is not accepted as `--json`).

### The one test command

```sh
python run_tests.py
```

This is the whole suite: 295 tests, standard-library `unittest`, deterministic
(fixed seeds), no network, no Go, no third-party packages, about a minute and a
half on the machine above. It runs from a fresh clone and from any working directory.
Options: `-v` (every test id), `-q` (dots only), `-k KEYWORD` (tests whose id
contains KEYWORD), `-f` (stop at first failure), `--list` (ids only).

The suite runs in about a minute and a half; the last complete run before
submission reported:

```
ran 295 tests in 79.6s: 295 passed, 0 failed, 0 errors, 0 skipped
```

### What the suite checks, and against what

Correctness is defined by IEEE 754 round-to-nearest, ties-to-even, and checked
against **independent oracles** — never the same code twice:

- **CPython 3.13.5**: `float()`, `repr()`, `float.hex()` / `float.fromhex()`,
  `Decimal.from_float`, `math.nextafter`, `math.ulp`, `math.fsum`, `Fraction`,
  `struct`.
- **Go 1.26.5**: `strconv.ParseFloat` and `strconv.FormatFloat(…, -1, 64)` — a
  second implementation written independently, in another language.
- **An exact-rational reference** (`test_parse.TestExactRationalOracle`, 7
  tests, 4,414 literals): the literal is turned into an exact `Fraction` and
  compared with integer arithmetic against the two binary64 values that
  straddle it — no float rounding, no `Decimal`, and no code from the package
  under test. It uses a different classification from the product's (bit-length
  estimate, normal and subnormal grids, explicit overflow and underflow
  thresholds) and covers random literals, the subnormal grid and the
  `2^-1075` tie, the smallest normal and its midpoint with the largest
  subnormal, the overflow threshold (the midpoint between the largest finite
  value and `2^1024`, which ties to infinity), exact midpoints between random
  normal and subnormal neighbours with one-decimal-unit perturbations, the
  `2^53` integer boundary, and 800+-digit literals that take the sticky-tail
  path (including the kept+1 carry and the classic "round kept+1 as exact" bug,
  which this test fails on). The oracle also checks itself against CPython
  before judging the product, so a bug in the oracle cannot hide a bug in
  floatlens.

The oracle outputs are frozen in `tests/vectors/*.json` (seed 20261219, generated
by `tools/gen_vectors.py`), so the test command needs neither Go nor the exact
CPython version used to make them. Seven files:

| File | Vectors | Oracle |
|---|---|---|
| `parse_cpython.json` | 3,576 | CPython `float()` |
| `parse_go.json` | 3,574 | Go `strconv.ParseFloat` |
| `format_cpython.json` | 8,543 | CPython `repr()` |
| `format_go.json` | 8,534 | Go `strconv.FormatFloat` |
| `exact_cpython.json` | 8,536 | CPython `Decimal.from_float` |
| `neighbors_cpython.json` | 2,189 | CPython `math.nextafter` / `math.ulp` |
| `fsum_cpython.json` | 410 | CPython `math.fsum` |

`tests/test_vectors.py` also asserts the two oracles agree on the 3,574 literals
they share (CPython has two extra: `-nan` and `+nan`, which Go rejects), apart
from NaN payloads, and pins every divergence (see Conventions).

On top of the frozen vectors, the suite runs **live differential tests** against
CPython in the same process (3,000 random in-grammar literals, 3,000 full-range
literals, 120 exact midpoints between random neighbours, 80 literals adjacent to
midpoints, 5,000 normal values against `repr`, 1,500 subnormals, every power of
two, 3,000 `nextafter` steps, 3,000 `ulp`, 2,000 exact expansions, 1,000 `fsum`
loops (some skipped when `math.fsum` itself overflows), 300 exact-vs-`Fraction` sums), **property tests** (round-trip
`parse(format(x)) == x` over 1,500 random values plus 2,400 formatter patterns;
every digit count is minimal; truncation never round-trips), **mutation fuzzing**
(15,000 mutated literals against the oracle; 40× random CLI arguments never
traceback), and the **hostile-input suite** (`tests/test_hostile.py`).

`python tools/gen_vectors.py --check` re-runs both oracles on this machine and
confirms the checked-in vectors are byte-for-byte reproducible (requires Go on
`PATH`; development only, not needed to run the tests). `--no-go` skips the Go
half.

During development the parser and formatter were also cross-checked, outside
the suite and not shipped, against three further implementations, with zero
mismatches on the product:

- **Ryu in libstdc++** (`std::from_chars` / `std::to_chars`, GCC 16.1): 53,673
  literals parsed and 30,000 random 64-bit patterns formatted, including
  midpoints, subnormals and 800+-digit literals.
- **The C library's `strtod`** (mingw-w64, GCC 16.1): 32,337 literals. That
  library had one bug of its own (`strtod("1.320736327839163e+269")`), which
  floatlens gets right.
- **An exact-`Fraction` reference** (the same method as
  `TestExactRationalOracle`): 24,442 literals.

Those runs need a C/C++ compiler and are not part of the one test command.

The library API mirrors the CLI: `parse_bits`, `parse`, `format_bits`,
`format_float`, `shortest_digits`, `exact_decimal`, `breakdown`, `hex_float`,
`bits_of`, `float_of`, `decode_bits`, `next_float`, `prev_float`, `ulp`,
`ulp_distance`, `exact_sum`.

## Conventions

These choices are deliberate; each is pinned by a test.

- **The decimal grammar is strict and ASCII-only** (see `decimal_parse.py`):

  ```
  literal = [sign] (number | special)
  sign    = "+" | "-"
  number  = (digits ["." [digits]] | "." digits) [("e" | "E") [sign] digits]
  special = "inf" | "infinity" | "nan"    (case-insensitive)
  ```

  Accepted: `+0.0`, `000000000000000000000.5`, `5e-00000000000000000000001`,
  `1.` + 400 zeros, `+.5`, `-.5`, `5.`, `1E-5`, `Infinity`, `+nan`, `-nan`.
  Rejected with `ParseError`: empty strings, any surrounding whitespace,
  underscores, non-ASCII digits or signs, `nan(1)`, hex floats, `1e`, `.e1`,
  `.`, `1.2.3`, control characters, non-strings.

- **NaN.** Every NaN spelling parses to the canonical quiet NaN
  `0x7ff8000000000000`, with the sign bit kept (`-nan` → `0xfff8000000000000`).
  Formatting any NaN prints `nan` (or `-nan` in `bits`/`hex_float`); the
  payload is not rendered. Go's `ParseFloat` returns `0x7ff8000000000001` and
  rejects `-nan`/`+nan`; Go's payload difference is pinned in `test_vectors.py`.

- **Zeros and the ordered line.** `-0.0` (`0x8000000000000000`) and `+0.0`
  (`0x0000000000000000`) are distinct bit patterns that compare equal, so
  `prev_float`/`next_float` work on one ordered line where both zeros are the
  same point (ordered index 0). Therefore:
  `next_float(-0.0)` and `next_float(0.0)` are `5e-324`;
  `prev_float(0.0)` and `prev_float(-0.0)` are `-5e-324`;
  `prev_float(5e-324)` is `0.0` (bits `0x0000000000000000`);
  `next_float(-5e-324)` is `+0.0` (bits `0x0000000000000000`).
  C's `nextafter` returns `-0.0` for that last step; floatlens returns `+0.0`
  and the difference is pinned in `test_vectors.py` and `test_hostile.py`.
  `-nan` keeps its sign bit in `parse`/`bits` but formats as `nan`, while
  `hex_float` renders `-nan`.

- **Saturation at infinity.** `next_float(+inf)` is `+inf`, `prev_float(-inf)`
  is `-inf`, `prev_float(+inf)` is the largest finite value and
  `next_float(-inf)` is the most negative finite value. Only NaN raises
  `NotFiniteError` for `next`/`prev`.

- **ULP distance is signed.** `ulp_distance(a, b)` = ordered index of `b` minus
  ordered index of `a`, so it is positive when `b > a`, both zeros have index
  0, and infinities sit one step beyond the largest finite values:
  `ulp_distance(MAX, inf) = 1`, `ulp_distance(1.0, inf) = 2^62`,
  `ulp_distance(-inf, inf) = 2 * 0x7ff0000000000000 = 18437736874454810624`.
  `ulp(x)` and `exact_decimal(x)` raise `NotFiniteError` for inf and NaN; the
  CLI's `exact` instead prints the name (`inf`, `nan`) with exit 0, because
  there is nothing to expand.

- **`shortest_digits(bits)`** takes a 64-bit pattern and returns
  `(digits, exponent)`; zero, inf and NaN raise `ValueError` because they have
  no significant digits.

- **Shortest formatting matches CPython `repr` notation.** Fixed notation for
  values with decimal exponent from −4 up to 15, scientific otherwise (`1e+16`,
  `1e-05`); integers print with `.0` (`1.0`, `9007199254740992.0`); the exponent
  has a sign and at least two digits. The digit string is the fewest digits that
  round-trip to the same 64 bits, with ties-to-even parses.

- **Result shape.** One value gives one result; several values give one result
  per value (with `--json`, a single object or a list). `ulp` with two values
  gives their distance; with any other count it gives the ULP of each.

- **Freezing rule.** Oracle vectors are never regenerated to make a failing
  test pass. `--check` must agree byte-for-byte before `tests/vectors/` changes.

## Discipline: Precision

Every claim below names the tests behind it. Run `python run_tests.py -v` for
the full list, or `python run_tests.py -k <word>` for one area.

### Edge cases covered

| Case | Tests (module.Class.method) |
|---|---|
| empty / whitespace input | `test_hostile.TestHostileLiteralsRejected.test_empty_and_whitespace`, `.test_empty_input_message_names_the_problem`, `.test_padded_literals`; `test_hostile.TestHostileCli.test_empty_and_whitespace_arguments`; `test_hostile.TestCliStreams.test_empty_and_unterminated_files`; `test_parse.TestRejected.test_rejected_literals` |
| Unicode line/paragraph separators (VT, FF, FS, GS, RS, NEL, LS, PS) do not split a line | `test_hostile.TestCliStreams.test_unicode_line_separators_do_not_split_a_line` |
| `-f` files: CR / CRLF / LF, unterminated last line, empty file, blank line, BOM | `test_hostile.TestCliStreams.test_lone_cr_crlf_and_lf_all_end_lines`, `.test_empty_and_unterminated_files`; `test_hostile.TestHostileCli.test_file_with_crlf_lf_and_blank_lines`, `.test_file_with_blank_line_is_rejected_cleanly`, `.test_utf8_bom_at_start_of_file_is_not_stripped`, `.test_stdin_dash_reads_values` |
| strict UTF-8 input under a non-UTF-8 locale; ASCII-only diagnostics | `test_hostile.TestCliStreams.test_stdin_is_strict_utf8_whatever_the_locale`, `.test_non_ascii_arguments_give_ascii_diagnostics`; `test_hostile.TestHostileCli.test_invalid_utf8_on_stdin_exits_2`, `.test_binary_file_exits_2`; `test_cli.TestCompactErrorsAndEncoding.*` (4 tests) |
| closed / broken stdout pipe, closed stderr, `sys.stdout`/`sys.stderr`/`sys.stdin` = `None` | `test_hostile.TestCliStreams.test_broken_stdout_pipe_exits_zero_without_noise`, `.test_closed_stdout_descriptor_in_process`, `.test_closed_stderr_and_missing_stderr_never_leak_to_stdout` |
| bit-pattern arguments: ASCII whitespace only, unicode whitespace rejected | `test_hostile.TestCliStreams.test_bit_pattern_arguments_accept_only_ascii_whitespace`; `test_cli.TestStrictBitPatterns.*` (6 tests) |
| `-f` on a missing file, a directory, or unreadable | `test_hostile.TestCliStreams.test_missing_and_unreadable_files_are_usage_errors`; `test_hostile.TestHostileCli.test_file_that_is_a_directory_exits_2`, `.test_file_missing_exits_2` |
| option names matched exactly; truncated options like `--jso`, `--as-bit`, `--ra`, `--allow` are usage errors | `test_hostile.TestHostileCli.test_truncated_options_are_usage_errors_not_abbreviations` |
| options and values interleaved in any order; `--` makes everything after it a literal; unknown or misplaced options still exit 2 | `test_cli.TestIntermixedOptions.*` (11 tests, run on Python 3.11, 3.12 and 3.13) |
| `-f` opened lazily: a usage error never opens the file or leaks the stream; a failing close() after a successful read is swallowed | `test_hostile.TestCliStreams.test_file_option_is_never_left_open_by_a_usage_error`, `.test_failing_close_of_the_input_file_does_not_fail_the_command` |
| full output device (ENOSPC, EFBIG, EDQUOT) exits 1 with one `cannot write output` line | `test_hostile.TestCliStreams.test_disk_full_on_stdout_exits_1_without_losing_the_diagnostic` |
| huge exponents, O(len) time | `test_hostile.TestHugeInputs.test_huge_exponents`; `test_parse.TestLargeAndHostileLiterals.test_huge_exponents_are_cheap_and_correct`, `.test_overlong_significant_with_huge_exponent` |
| 10,000+ digit literal | `test_hostile.TestHugeInputs.test_massive_digit_strings`, `.test_sticky_tail_just_above_midpoint_at_100k_digits`; `test_parse.TestLargeAndHostileLiterals.test_long_literal_10000_digits`, `.test_repeating_long_literal`, `.test_digits_beyond_cap`, `.test_sticky_tail_beyond_cap_just_above_midpoint`, `.test_cap_constant`, `.test_leading_zeros_do_not_count_as_significant` |
| subnormals `5e-324`, `1e-323`, `1e-324` | `test_parse.TestRoundingBoundaries.test_subnormal_grid_ties`; `test_format.TestShortestProperty.test_subnormals_match_cpython_repr`; `test_format.TestKnownValues.test_notable_boundaries`; `test_bits.TestHexFloat.test_known_spellings` |
| underflow tie at `2^-1075` (both sides) | `test_hostile.TestAmbiguousLiterals.test_underflow_tie_exact`, `.test_table`; `test_parse.TestRoundingBoundaries.test_underflow_boundary` |
| overflow tie at `2^1024 − 2^970` (both sides) | `test_hostile.TestAmbiguousLiterals.test_overflow_tie_exact`, `.test_table`; `test_parse.TestRoundingBoundaries.test_overflow_boundary`; `test_exactsum.TestKnownSums.test_overflow_tie_rounds_to_inf`, `.test_overflow_just_below_midpoint_stays_finite` |
| midpoint digit bound behind the 800-digit sticky tail (≤ 768 significant digits) | `test_parse.TestMidpointDigitBound.test_every_midpoint_fits_in_the_sticky_tail_budget` |
| midpoint ties-to-even (`9007199254740993`, `9007199254740995`, `1 + 2^-53`) | `test_parse.TestRoundingBoundaries.test_midpoint_ties_to_even_integers`, `.test_midpoint_at_one_plus_half_ulp`; `test_hostile.TestAmbiguousLiterals.test_half_way_at_power_of_two_boundaries`, `.test_table`; `test_parse.TestOracleDifferential.test_midpoints_between_random_neighbours`, `.test_adjacent_to_midpoints`; `test_parse.TestExactRationalOracle.test_exact_midpoints_and_their_neighbours`, `.test_subnormal_midpoints`, `.test_long_literals_use_the_sticky_tail_correctly` |
| `-0`, `-0.0`, `+0` | `test_parse.TestBasicValues.test_zero_and_signed_zero`; `test_format.TestSpecialValues.test_zero`; `test_ulp.TestNextPrev.test_known_steps`; `test_hostile.TestHostileApiInputs.test_prev_next_walk_across_zero`; `test_exactsum.TestKnownSums.test_signed_zero_inputs_give_positive_zero`, `test_exactsum.TestAsDictAndApi.test_zero_sum_with_all_negative_zero_inputs` |
| `nan`, `-nan`, `inf`, `-infinity`, `infinity` | `test_parse.TestBasicValues.test_specials`; `test_format.TestSpecialValues.test_infinities`, `.test_nan_payload_and_sign_are_not_rendered`; `test_bits.TestDecode.test_decode_inf_and_nan`; `test_hostile.TestHostileApiInputs.test_non_finite_operations_raise_not_finite`; `test_hostile.TestHostileCli.test_non_finite_operations_exit_3`, `.test_exact_of_non_finite_prints_its_name`; `test_cli.TestNextPrevUlpCommands.test_nan_without_dash_parses_as_literal` |
| hex floats, unicode digits, underscores, `1e`, `.e1`, `.`, `1.2.3` rejected | `test_hostile.TestHostileLiteralsRejected.test_syntax_near_misses`, `.test_non_ascii_digits_and_signs`, `.test_embedded_control_characters`, `.test_non_string_inputs`, `.test_parse_error_messages_never_echo_unbounded_input`, `.test_long_invalid_literal_error_is_shortened`; `test_parse.TestRejected.test_rejected_literals`, `.test_accepted_edge_syntax`, `.test_parse_error_is_value_error`, `.test_rejects_non_string`; `test_cli.TestStrictBitPatterns.*` (6 tests); `test_hostile.TestMutationFuzz.test_parser_mutations_match_oracle` |
| `1e23` vs `9.999999999999999e22` | `test_format.TestKnownValues.test_known_decimal_renderings`, `.test_rounding_up_to_next_power_of_ten`; `test_cli.TestBitsAndInfoCommands.test_info_json`; selftest check `1e23 shortest` |
| largest subnormal / smallest normal midpoint | `test_hostile.TestAmbiguousLiterals.test_table`; `test_parse.TestOracleDifferential.test_adjacent_to_midpoints`; `test_parse.TestRoundingBoundaries.test_subnormal_grid_ties`; `test_format.TestKnownValues.test_notable_boundaries` |
| `2^53` family | `test_parse.TestRoundingBoundaries.test_midpoint_ties_to_even_integers`; `test_format.TestNotationThresholds.test_threshold_at_sixteen`, `.test_integer_values_get_dot_zero`; `test_format.TestShortestProperty.test_all_powers_of_two_round_trip_and_match` |
| random 64-bit round-trip `parse(format(x)) == x` | `test_format.TestShortestProperty.test_random_round_trip_own_parser`, `.test_random_matches_cpython_repr`, `.test_every_digit_count_is_minimal`, `.test_no_shorter_spelling_survives_a_truncation`; `test_hostile.TestMutationFuzz.test_formatter_round_trip_on_random_patterns`, `.test_shortest_output_has_no_avoidable_digits`; `test_bits.TestBitsOfFloatOf.test_roundtrip_for_every_random_pattern` |
| interpreter digit limit lowered to 640 (`PYTHONINTMAXSTRDIGITS`, `-X int_max_str_digits`) | `test_hostile.TestInterpreterLimits.test_cli_output_identical_with_lowered_digit_limit_env`, `.test_cli_output_identical_with_lowered_digit_limit_x_flag`, `.test_library_under_lowered_limit_in_process`, `.test_digits_helpers_match_decimal_oracle` |

### Hostile input, by category

Judges are invited to feed empty, malformed, huge and ambiguous input.
`tests/test_hostile.py` (1359 lines, 66 tests) covers all four against both the
library API and the real CLI through subprocesses:

- **Empty and malformed:** empty strings, whitespace-only, NUL bytes, control
  characters in every position, zero-width characters, UTF-8 BOM in a file,
  CRLF/LF/CR/blank lines, non-ASCII digits and minus signs, 121 syntax
  near-misses, non-string inputs, non-UTF-8 bytes on stdin and in files, missing
  files and directories.
- **Huge:** digit strings up to 200,000 digits, exponents with 100,000 digits,
  a literal whose tail sits a hair above a midpoint at 100,000 digits, a 50,000
  element `exact_sum`, error messages capped in length.
- **Ambiguous:** exact ties at power-of-two boundaries, underflow tie
  `2^-1075`, overflow tie `2^1024 − 2^970`, 752-digit midpoint literals, all
  checked against CPython.
- **CLI robustness:** random argument fuzz never produces a traceback and
  exits only 0, 2 or 3; `--json` never mixes diagnostics into stdout; unknown
  commands and options exit 2; option names are matched exactly, so a
  truncated option (`--jso`, `--as-bit`, `--ra`, …) is a usage error rather
  than a silent abbreviation of `--json`, `--as-bits`, `--raw`.
- **Streams and descriptors** (`TestCliStreams`, 14 tests): the eight Unicode
  separators that `str.splitlines()` honours (VT, FF, FS, GS, RS, NEL, LS, PS)
  do not split a line, in a file or on stdin, for decimals and bit patterns;
  lone CR, CRLF, LF, an unterminated last line, an empty file and blank lines;
  strict UTF-8 on stdin under a `latin-1`, `cp1252` and `ascii` locale; ASCII
  diagnostics under `PYTHONIOENCODING=ascii`; bit-pattern arguments taking
  ASCII whitespace only; a broken stdout pipe (4000 lines, 3 attempts) exiting
  0 with no `Exception ignored`; closed stdout (0 / 0 / 0 / 2 for parse, parse
  --help, --help, no command); closed stderr and `sys.stderr = None` dropping
  the diagnostic while keeping exit 2 or 3 and never writing it to stdout; a
  simulated full disk (ENOSPC, EFBIG and EDQUOT with plain `OSError`s, and each
  also checked as a named-file error) exiting 1 with `cannot write output` on
  stderr, while an `OSError` that names a file stays inside `internal error`;
  and the `-f` stream opened lazily under `-X dev -W error::ResourceWarning`,
  where a usage error after `-f FILE` (unknown option, `--jso`, `--json=maybe`,
  `--file` without its argument) exits 2 with no `ResourceWarning`, no
  `unclosed file` and no `Exception ignored`, while a repeated `-f` reads the
  last file and closes it; a close() that fails after the input was read
  (OSError or ValueError) is swallowed and the command still exits 0.
- **Interpreter limits on huge integers** (`TestInterpreterLimits`, 4 tests):
  CPython 3.11+ refuses `int`/`str` conversion beyond
  `sys.get_int_max_str_digits()` (default 4300, but `PYTHONINTMAXSTRDIGITS=640`
  or `-X int_max_str_digits=640` lowers it to 640). floatlens accepts up to
  801 significant digits, prints exact expansions of up to 1076 digits, and
  its `sum` exact line can run to 1394 characters (`MAX + 5e-324`). The CLI's
  stdout, stderr and exit code are therefore compared byte-for-byte between the
  default interpreter and both lowered-limit spellings across 36 commands
  (parse, exact, info, sum, format, bits, selftest, `-f -`) plus two `-f FILE`
  runs; the library is exercised in-process under the 640 limit; and the
  chunked decimal helpers are checked against a `Decimal` oracle from 1 to
  1500 digits.

### Hostile-input tests: self-contained where it matters

The stream tests call `run_cli` (a real subprocess) or a tiny `-c` snippet so
they also cover interpreter start-up and exit-time flush behaviour, without
relying on bash or any shell redirection — the same tests run on Windows,
macOS and Linux. They use temporary files only and leave no state behind.

### Limits (honest list)

- **Binary64 only.** No float32, float16, float128, or decimal64 types.
- **No hex-float input.** `0x1.999999999999ap-4` is output (`hex_float`,
  `format` takes a bit pattern), not accepted as a literal.
- **No `nan(payload)` input** and no signaling-NaN arithmetic: NaN is a single
  value with a sign and a payload that is preserved in bits but not rendered by the formatter.
- **Strict grammar, on purpose.** This parser deliberately rejects syntax
  CPython's `float()` accepts — see the divergence table below. It is a strict
  interchange parser, not a "be liberal in what you accept" parser.
- **Python floats only in the library API.** `exact_sum` coerces `int`/`bool`
  via `float()`, which raises `ValueError` for integers too large to represent;
  it does not sum arbitrary-precision decimals. The decimal core (`parse_bits`,
  `format_bits`, etc.) is integer-only.
- **No transcendental functions.** No `sin`, `log`, `pow`; only the rounding
  decisions IEEE 754 defines as correctly rounded.
- **Performance is not the goal.** Big-integer algorithms are used throughout;
  huge literals are handled in O(len) time, but no attempt is made to match
  hardware strtod speed. The full suite takes about a minute and a half.
- **Lowered interpreter digit limits are handled, not tested exhaustively.**
  The suite proves the CLI, library and test helpers are unaffected by
  `PYTHONINTMAXSTRDIGITS=640` / `-X int_max_str_digits=640` (the lowest value
  CPython accepts) on the listed commands and inputs, whose lengths reach the
  product's 801-digit input cap, the 1076-character exact expansion of
  `5e-324` and the 1394-character `sum` exact line. The unlimited setting
  (`0`) is not separately tested.
- **Oracle availability.** The frozen vectors were generated with CPython
  3.13.5 and Go 1.26.5. Live differential tests use whatever CPython runs the
  suite; Python's `repr` and `float` have been stable for binary64 since 3.1,
  and the frozen vectors guard against drift. `math.ulp`/`math.nextafter`
  behaviour is checked against the frozen vectors, not only the live one. The
  exact-`Fraction` oracle needs no float implementation at all, so the parsing
  results do not depend on which CPython version runs the suite.
- **A single very long line is buffered whole.** `-f` reads line by line, so a
  file of many lines is never held in memory as raw bytes, but one line is
  decoded and parsed as one string. A multi-gigabyte line with no newline is
  therefore bounded by available memory (and an exponent of millions of digits
  costs time linear in its length, not less). No size cap is imposed; this is
  a deliberate limit, not an error path.
- **Rubric weights are not published.** The 30 / 30 / 20 / 20 breakdown in the
  rubric map below is our own reading of the brief, not a claim about the
  judges' scoring.
- **Go oracle NaN payload.** Go returns `0x7ff8000000000001`.
- **PLAN.md is the pre-kickoff plan** and has minor drift from the shipped
  code (it says `ulp_distance` is absolute, uses `--selftest`, and mentions
  pytest). This README describes what the code and tests actually do.

### Intentional divergences from CPython `float()`

| Input | CPython `float()` | floatlens | Why |
|---|---|---|---|
| `' 1 '`, `'\t1.5\n'`, `'\xa01'` | accepted (strips whitespace) | rejected | grammar has no surrounding whitespace |
| `'1_000'`, `'1_0.5'`, `'1.0_0'` | accepted (PEP 515 underscores) | rejected | strict grammar; `_` is not a digit |
| `'١'`, `'１'`, `'1٢'` | accepted (Unicode decimal digits) | rejected | ASCII digits only |
| `'-nan'`, `'+nan'` | accepted | accepted (sign kept) | **Go rejects these**; pinned in vectors |
| `'nan(1)'` | rejected | rejected | no payload syntax |
| `'0x10'` | rejected | rejected | no hex integer literals |
| `'1．5'` (fullwidth dot) | rejected | rejected | ASCII punctuation only |
| `'inf'`, `'-infinity'`, `'NAN'` | accepted | accepted | case-insensitive specials |
| `'.5'`, `'5.'`, `'1.'`, `'+.5'` | accepted | accepted | allowed by grammar |
| `'5e-00000000000000000000001'` | accepted | accepted | leading zeros in exponent are fine |
| `'1e999999999999999999999'` | overflow → `inf` | accepted, saturates exponent → `inf` | O(len) |
| `'1e-999999999999999999999'` | underflow → `0.0` | accepted, saturates exponent → `0.0` | O(len) |

Other differences: floatlens returns `0x7ff8000000000000` for NaN (CPython
produces the same canonical quiet NaN on x86-64 in practice, but this is not
guaranteed by the language); floatlens exposes signed zero and NaN sign in bit
patterns, which CPython's value model hides.

## Main decisions

- **Integer-only core.** Every rounding decision compares integers. The only
  `struct` use is moving 64 bits to and from a Python `float`; the only `float`
  constants are the infinities and NaNs themselves. Verified by inspection:
  no `float()`, `Decimal`, or `math` in the product rounding path.
- **One shared rounding engine.** `round_ratio_to_bits` (in `rounding.py`) is
  used by both the decimal parser and `exact_sum`. One place to be correct, one
  place to test.
- **Sticky tail at 800 significant digits.** Every binary64 rounding midpoint
  in decimal, stripped of trailing zeros, has at most 768 significant digits.
  Keeping 800 digits and replacing the rest by a single non-zero "sticky" digit
  therefore cannot move a literal across a midpoint. The argument is at the
  `MAX_SIGNIFICANT_DIGITS` definition in `decimal_parse.py` and at the top of
  `test_parse.TestMidpointDigitBound.test_every_midpoint_fits_in_the_sticky_tail_budget`,
  which pins the bound three ways: the largest odd significand (`2^54 − 1`) in
  every one of the 2,046 exponent classes; the three boundary midpoints that
  actually reach 768 digits (the last subnormal pair, the largest-subnormal /
  smallest-normal tie, and the last value below `2^-1021` with `2^-1021`); and
  20,000 random adjacent pairs, each checked to tie to even. Tests at 100,000
  digits then exercise the sticky tail itself.
- **Exact sum as an integer.** Every binary64 is an integer multiple of
  `2^-1074`, so `exact_sum` counts those units in a Python `int` and rounds
  once. That is why the exact sum of 50,000 values is fast and exact, and why
  `sum` can show both the exact answer and why naive addition differs.
- **Independent oracles, frozen.** CPython and Go agree on the shared corpus;
  the two places they disagree (NaN payload, zero-crossing sign) are pinned
  explicitly rather than hidden. Vectors are checked in so the one test command
  needs nothing beyond Python.
- **Strict grammar, documented divergences.** The parser rejects rather than
  guesses. Every known divergence from CPython `float()` is listed above and in
  `decimal_parse.py`.
- **The CLI never crashes.** Diagnostics are one line on stderr, bounded in
  length so a 100,000-digit bad input cannot flood the terminal, and no
  traceback is ever printed. Exit codes are part of the interface. Streams are
  handled the way a pipeline expects: input is strict UTF-8 and read line by
  line; a closed stdout pipe exits 0 silently; diagnostics never fall back to
  stdout and are ASCII-escaped; `-h`/`--help` goes through the same flush path
  as every other command (argparse's own `exit()` is replaced).
- **Tests are the specification.** Every claim in this README maps to a named
  test; `PLAN.md` records the plan, but README and tests record what shipped.

## How AI tools were used

This project was built during the 72-hour Code Olympics window with **Claude
Code** (Anthropic's agentic coding CLI) as an AI pair-programming assistant. It
helped draft the code, tests, vector generator, and this README, and ran the
suite. The human author directed the design, chose the features, reviewed every
change in the commit history, and can explain every part of the code.

No third-party source code was copied. The only external code in the repository
is oracle output (test data, not product code) generated by CPython's and Go's
standard libraries. The product modules import nothing outside Python's
standard library; the test suite imports only the standard library and
`tests.support`; `tools/gen_vectors.py` is development-only and is not needed
to run the tests. No paid APIs, no network access at test time, no secrets.

## Project layout

```
floatlens/
  bits.py          64-bit constants, struct glue, classification, hex float
  rounding.py      the one integer rounding engine (round_ratio_to_bits)
  decimal_parse.py strict grammar parser + correctly rounded parse_bits/parse
  dragon4.py       shortest round-trip formatter (Burger–Dybvig / Dragon4)
  exact.py         dyadic decomposition + exact decimal expansion
  _digits.py       chunked decimal text <-> int, independent of the interpreter digit limit
  exactsum.py      exact summation of binary64 values + rounded result
  ulp.py           ordered index, next/prev, ulp, signed ulp_distance
  selftest.py      16 one-screen checks behind `python -m floatlens selftest`
  cli.py           argparse CLI: parse, format, exact, bits, info, next, prev, ulp, sum, selftest
tests/
  support.py       shared helpers (CPython oracle calls, random bit patterns)
  test_parse.py    grammar, rounding boundaries, large/hostile literals, CPython differential, exact-Fraction oracle, midpoint digit bound
  test_format.py   shortest property, notation thresholds, CPython repr comparison
  test_bits.py     masks, struct agreement, classification, hex float round-trips
  test_exact.py    dyadic decomposition, exact expansion vs Fraction/Decimal
  test_ulp.py      next/prev, ulp, signed distance, math.nextafter/ulp oracles
  test_exactsum.py exactness vs Fraction, math.fsum oracle, specials, overflow
  test_hostile.py  empty/malformed/huge/ambiguous input, mutation fuzz, CLI subprocess fuzz
  test_cli.py      every subcommand, JSON shape, exit codes, encoding, options in any position, `--`
  test_vectors.py  the seven frozen oracle files, both-oracle agreement, pinned divergences
  vectors/         frozen oracle vectors (JSON, seed 20261219)
tools/
  gen_vectors.py   development-only generator for tests/vectors/ (needs Go for the Go half)
run_tests.py       the one-command single entry point for the whole suite
docs/
  demo.mp4         80-second terminal recording of a real session (295-test suite)
  demo-poster.png  poster frame of the recording
PLAN.md            pre-kickoff plan (minor drift; README is authoritative)
LICENSE            MIT
```

## Rubric map

| Criterion | Where to look |
|---|---|
| Functionality (30) | Ten CLI subcommands with human and JSON output, `--bits`/`--raw`/`-f -`, exit codes, `selftest`, importable library API |
| Discipline Mastery (30) | Correctness defined by IEEE 754; two frozen oracles (CPython, Go) plus an exact-`Fraction` reference; 295 tests including hostile-input and stream suites, mutation fuzz, property tests; named edge-case table; honest limits and divergence table; frozen vectors |
| Code Quality (20) | Pure functions over `int`; one algorithm per module; stdlib only; typed and documented; one shared rounding engine; no tracebacks on any input |
| Innovation (20) | Hand-built Dragon4 and midpoint rounding, verified against CPython and Go; exact summation that shows *why* `0.1 + 0.2 ≠ 0.3`; sticky-tail 800-digit shortcut for 100,000-digit input |

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 floatlens contributors.
