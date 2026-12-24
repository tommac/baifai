# The same programs in Python and in BAIFAI's own language

2026-12-24. Ten programs of 158 to 237 lines, written first in Python and then in compact BAIFAI (`!bf2`). One author wrote both, so the numbers show one way of writing BAIFAI. The order was to do the same work, turn every example call into a test and leave nothing out. Two of twelve programs were not translated (`integer_spreadsheet`, `stack_machine`). The files are in [pairs/](pairs/) as they were delivered.

**BAIFAI takes more than twice the text: +117%.** Nine programs compile: 22,421 tokens in BAIFAI against 10,337 in Python, without comments, docstrings, blank lines and tests. The range is +32% to +227%. These are visible `o200k_base` tokens of the finished source. They are not provider totals, and they don't show what writing the programs cost.

| Program | Python | BAIFAI | |
|---|---:|---:|---:|
| warehouse_inventory | 1,060 | 1,404 | +32% |
| music_theory | 1,345 | 1,862 | +38% |
| boolean_logic | 1,457 | 2,886 | +98% |
| round_robin | 1,307 | 2,584 | +98% |
| classical_ciphers | 1,021 | 2,149 | +110% |
| life_grid | 898 | 2,063 | +130% |
| deterministic_maze | 1,099 | 2,772 | +152% |
| transit_router | 1,176 | 3,520 | +199% |
| knight_tour | 974 | 3,181 | +227% |
| markdown_outline, does not compile | 897 | 4,144 | +362% |

## Do they do the same?

- The nine programs pass their tests with the guest compiler. All 63 example calls expect what Python returns.
- `markdown_outline` declares a type with one variant, which is refused, and has further faults behind that one.
- 44 more inputs were tried in both languages. Where Python returns a value, five results differ: double negation is not simplified (two cases), notes such as `Eb5` are unknown (two), and letters beyond ASCII keep their case (one).
- Python stops with an error in 21 of the 44. BAIFAI returns an ordinary value in 12 of these, for example an allocation for an article that does not exist. In the other nine it returns something empty. `validate_order` and `check_results` are defined and never called.

So the BAIFAI programs do less than the Python ones, and a complete translation would be longer still.

## Where the text goes

The BAIFAI text was rewritten by a script as if a feature existed, and counted again. **None of this is built**, and an author might use a feature better or worse than the script does.

| If BAIFAI had | alone | all up to here | against Python |
|---|---:|---:|---:|
| nothing new | | 22,421 | +117% |
| library functions for sorting, order of text, bytes and lists | -3,440 | 18,981 | +84% |
| steps written inside `fold`, `map` and `filter` | -2,347 | 16,970 | +64% |
| joining any number of texts and numbers | -188 | 16,782 | +62% |
| no written measure for recursion | -697 | 16,408 | +59% |
| `get` with a zero default | -491 | 16,088 | +56% |
| short names for operators | -849 | 15,357 | +49% |
| no written result type | -811 | 14,955 | +45% |
| names for parameters instead of `$0` | -778 | 14,123 | +37% |
| calls without `@`, flat `let`, `if` with more branches, `&` with any number | -576 | 13,732 | +33% |

- **Notation alone is not enough.** All of it together leaves BAIFAI a third longer than Python.
- The largest part is work that Python's library does. Six sorting routines are written out in four programs, the order of two texts in three, and all nine wrap `byte_at`.
- 128 of 130 steps for `fold`, `map` and `filter` are used once. Each needs a name, a signature and its surroundings passed as arguments.
- What remains is the way the programs work: they pass whole states from step to step, handle text byte by byte and address fields by number.

## Loading a library is not safe yet

A `!bf2` file can name a compiled library with `!use "lib.bf" *`. The compiler then drops every declaration of the file itself without a message. A file whose only test is `(assert false)` is reported as total-proven, and `run` prints `0/0 test(s) passed`. This is the open row "Source text dropped without a diagnostic" in the [ledger](../../evolution/ITERATIONS.md). Compiled modules also leave out generic functions, so a library cannot offer one sort for every type.

## Run it again

```
python bench/complex/pairs.py tokens     # the first table
python bench/complex/pairs.py cost       # the second table
python bench/complex/pairs.py run        # guest compile and tests
python bench/complex/pairs.py expected   # expected values against Python's
python bench/complex/pairs.py probe      # the 44 further inputs
```
