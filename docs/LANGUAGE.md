# BAIFAI 2.0 — Language, SSA, Verification, and Evaluation Semantics

## 1. Content-Addressed Module Model

A BAIFAI 2.0 module separates **immutable semantic nodes (`nodes: BTreeMap<NodeId, Node>`)** from **mutable external symbol bindings (`aliases: BTreeMap<String, NodeId>`)** and **non-semantic verification certificates (`certs`)**.

- Declaration kinds (`k`): `"fn"` and `"test"`.
- Semantic identity (`NodeId`): 32-byte SHA-256 digest over alpha-canonical structural bytes. Register numbering (`%0..%R-1`), declaration ordering, module name, and external alias names do not alter standalone `NodeId`s.
- Mutual recursion forms a Strongly Connected Component (SCC) ordered by neutral structural pre-fingerprints; each member receives `NodeId_i = SHA256("BAIFAI2:SCC_MEMBER\0" || SccId || i)`.

## 2. Structural Type Universe

| Wire Form | Values & Semantics |
|---|---|
| `"unit"` | Singleton `null` (0-tuples canonicalize to `"unit"`) |
| `"bool"` | `false`, `true` |
| `"i64"` | Signed 64-bit two's-complement integer |
| `"bytes"` | Immutable byte array |
| `"str"` | Immutable UTF-8 string |
| `{"tuple": [T0, ...]}` | Positional product (`proj` index checked statically) |
| `{"sum": [T0, T1, ...]}` | Disjoint tagged union (`2..=255` variants); destructured exclusively via exhaustive `match` |
| `{"list": T}` | Immutable persistent sequence; out-of-bounds `list_get`/`list_set` returns `{"sum": ["unit", ...]}` |
| `{"map": [K, V]}` | Immutable persistent ordered map (`BTreeMap` total structural `Ord` for deterministic iteration) |

## 3. Flat Typed SSA & Block-Parameter CFG

Every executable region (`pre`, `post`, `dec`, `body`) contains one or more basic blocks `b0..bk`.

- Entry block `b0` MUST have empty block parameters (`"p": []`).
- **Operands:** inline `null` (`unit`), `true`/`false` (`bool`), 64-bit integer (`i64`), `"$i"` (function parameter), `"$ret"` (`post` return value), `"^i"` (current block parameter), `"%r"` (dominating SSA register).
- **SSA Dominance Law:** Register `"%r"` defined at `(def_block, def_idx)` MAY be read at `(use_block, use_idx)` iff `(def_block == use_block && def_idx < use_idx)` or `def_block` strictly dominates `use_block` from `b0` (`E_DOMINANCE`).
- **Structured Loop & Totality Law:** Any jump/branch edge `b_src -> b_dst` with `b_dst <= b_src` requires `b_dst` to declare `"loop": true` (`E_UNSTRUCTURED_LOOP`). Unless the node declares effect `"diverge"`, recursive functions and `"loop": true` headers MUST declare a `"dec"` (`i64`) termination measure (`E_DIVERGE`). At runtime and during verification, every recursive edge and loop back-edge enforces `0 <= next_dec < prev_dec` (`E_DEC_NEGATIVE`, `E_DEC_NOT_DECREASING`).

## 4. Effects, Capabilities, and Test Mocks

Effects: `"diverge"`, `"io.out"`, `"fs.read"`, `"clock"`, `"rand"`, `"net"`.

- Contracts (`pre`, `post`, `dec`) MUST be pure (`eff = []`) and terminating.
- `test` declarations MAY attach `"mocks": {"clock": [...], "rand": [...], "fs": {...}, "net": {...}}`, discharging mocked capability effects deterministically without host permissions.

## 5. First-Class Typed Holes (`hole`)

`[dst, "hole", hole_id, expected_type, ...hints]` types `%dst` as `expected_type` and marks the module `partial`.

- `baifai holes` emits a `HoleBrief` containing `expected_type`, `allowed_effects`, `in_scope` dominating definitions, active `path_conditions` (`pre` + dominating branch predicates), and `post_goal`.
- `baifai run --allow-partial` executes non-hole paths normally and reports `E_HOLE_REACHED` with concrete `frame_locals` value witnesses if a hole is dynamically reached.

## 6. Two-Tier Formal Verification (`baifai verify`)

For pure functions, `verify` checks arithmetic trap-freedom (`E_OVERFLOW`, `E_DIV_ZERO`, `E_TRAP`), callee preconditions, variant decrease, and `post` compliance under `pre`:

1. **Tier 1 (Built-in Native Rust):** Exact finite-domain exhaustion (`<= 256` states), Path-Sensitive Difference-Bound Matrix (`v_i - v_j <= c` over `i128`) relational/interval proof across `2^64` domains, and SplitMix64 inflection-boundary adversarial counterexample search confirmed on the Register VM.
2. **Tier 2 (Portable `QF_BV` SMT-LIB 2.6):** Bit-exact 64-bit bitvector lowering (`--emit-smt2` and automatic `z3` / `bitwuzla` / `cvc5` model solving + VM counterexample replay).

## 7. Structured Failure Witnesses

Text `Span`s do not exist in BAIFAI 2.0. Every diagnostic addresses `coord: {region, block, reg, op}` and attaches `details.in_scope` (static) or `witness: {entry_args, operands, frame_locals, call_stack}` (runtime). Failed `assert` instructions automatically decompose their defining comparison register so both evaluated sides appear in `witness.operands`.
