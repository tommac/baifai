# Compiler pass certificates

`make semantics` builds with the rebuilt guest and checks the four calls in
`selfhost.compile_wire_to_bf`. This is **translation validation**. Each passing
build gets proofs for its extracted Flat-SSA regions and a theorem for the
whole region table. The guest compiler itself is one of the inputs.

## Run

Use Python 3.9+, Rust, zstd and elan with the companion's Lean toolchain
(4.37.1 for these results). The companion is
[BAIFAIProver](https://baifai.dev/prover/) at the revision in
[prover.lock](../evolution/prover.lock). A revision that does not pin the compiler in use is
refused.
Full replay requires that separate checkout. It can remain read-only.
The first recording needs about 1.5 GiB of free space. Existing recordings
are replayed and audited on subsequent runs.

```sh
export BAIFAI_PROVER="$PWD/../BAIFAIProver"
cargo fetch --locked --manifest-path "$BAIFAI_PROVER/Cargo.toml"  # only if that file exists
make semantics
python3 -B verification/run.py renamed scc
python3 -B verification/run.py path/to/another.bfc
```

Use the final command after a guest rebuild. Additional files receive a
directory named `extra-<source SHA-256>`. Only consume `verified.bf` from
a successful invocation. Intermediate `output.bf` and diagnostic files are
retained even if a later gate rejects the candidate.

## What is checked

1. [Capture](../examples/capture.rs) runs the rebuilt guest entry and runs
   its four callees separately with each actual result as input to the next.
   The same linked value goes to the checker and encoder. The entry,
   individual passes and host comparison must agree. Only guest bytes can
   become the output.
2. [Reconstruction](passcheck.py) uses the independent BAIFAIProver wire
   model to reconstruct complete typed JSON value trees for
   `wire.parse_document` and `hash.integrate_wire_doc`. It checks
   declaration order, register numbering, types, contracts, metadata,
   resolved calls, recursive groups, mocks and aliases. The success payload
   of `check.check_module` must be the independently computed program ID.
   `bf.encode_module` must match every reconstructed byte. A second
   reconstruction of the inspected executable must recover the linked tree.
   It may number the same types in another order.
3. [Extraction](witness.py) flattens each region, turns block targets into
   instruction addresses and resolves direct, symbolic, self and SCC calls
   to node IDs. It interns exact descriptors and literals into a shared
   `labels.json` table. `Witness.lean` checks the projected source, document,
   linked region and decoded region with explicit register permutations.
   Identical projections share one definition. A swapped register or branch
   is sufficient to invalidate a certificate.
4. [Lean](Preservation.lean) uses BAIFAIProver’s actual Pipeline, Rename and
   Trace libraries. `all_prefixes` proves equality modulo register names
   after any number of steps. `returns_iff` covers both normal and explicit
   trap results. `library_correct` composes region equivalence by induction
   over call depth for an arbitrary common interpretation, including recursive
   calls. Every generated `program` theorem quantifies over interpretations,
   requests and call depths. The driver rejects missing claims and dependencies
   outside Lean's propext, Classical.choice and Quot.sound.
5. BAIFAIProver checks its pinned entry layouts and call targets. `Entry.lean`
   proves the same for the compiler in use, whose entry bytes must be the model's
   seven blocks with that compiler's own node IDs and type numbers. The Prover then independently
   records or replays the entire outer invocation, audits the compiler source
   and result, and locates the four actual call intervals in `passes.txt`.
   Exact returned bytes and both step counts must agree. The receipt binds
   the source, lowered wire, guest, output, proof and label table by digest.

## Evidence and remaining assumptions

[The seven-build run](results.json) covers 274 regions and 155,636,041 replayed
rows. The compiler alone accounts for 193 regions, 8,795 instructions and
175,630 output bytes. [The lineage record](../lineage/README.md) holds the
certificates of every compiler version. The sparse examples exercise ten nonidentity register
mappings. Run logs and full certificates live in `target/semantics/<case>/`.

The Lean theorem is about projected SSA under common primitive and call
interpretations. The Python extraction, wire reconstruction, label-to-operation
mapping, VM, recorder and host inspection remain trusted boundaries. The static
check preserves its input on success. Matching its success and identity does
not establish type soundness. The I/O example verifies compilation, with no
claim about real capability interactions. The compact frontend is upstream of
the wire proof. General proofs of the guest pass bodies for all possible inputs,
actual VM refinement, diagnostic completeness, host effects and resource accounting
remain open. See `docs/OBLIGATIONS.md` in the companion checkout.
Unsupported forms, including partial modules, tied recursive fingerprints,
numeric SCC calls and certificates as input, fail closed.

## C and C++ compiler layout and lookup

`make cc-proof` checks [CCompiler.lean](CCompiler.lean) directly with Lean; unlike
the pass certificates above, it does not need the separate BAIFAIProver checkout.
The checker audits all nine printed theorems and rejects `sorryAx` and axioms
outside `propext`, `Classical.choice` and `Quot.sound`. `make cc-check` runs this
proof gate before the BAIFAI and end-to-end compiler tests.

The universal results cover a Lean model of the algorithms in `cc.bfc`:
positive-alignment rounding, aligned and pairwise non-overlapping fields, fields
contained in the finally aligned record size, name-based field lookup, and
first-match, exact-argument-type function lookup with current-namespace priority
and global fallback. Concrete Lean examples have matching BAIFAI unit tests.
Nat arithmetic deliberately assumes nonnegative sizes without signed overflow;
positive field alignments are explicit premises.

This is **not a proof of the whole compiler**. The correspondence between Lean
and BAIFAI is reviewed and sample-tested, not extracted or generally proved.
Parsing, type checking beyond exact overload selection, C/C++ semantic
preservation, diagnostics, termination and emitted AArch64 remain outside these
theorems. The compiler supports an initial source subset and is tested rather
than `build-total`-proven.
