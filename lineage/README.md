# Compiler lineage

This folder records every version of the BAIFAI compiler, back to the first. For each version, anyone can check that the binary is what its source says, that the version before it builds it, and which functions changed. Check one step or the whole chain.

| Version | Date | Functions | Changed | Added | Binary SHA-256 |
|---|---|---|---|---|---|
| 1 | 2026-12-19 | 175 | | 175 | `be62f1b7813237ee…` |
| 2 | 2026-12-20 | 178 | 15 | 3 | `4542965b0d9f24e6…` |
| 3 | 2026-12-23 | 181 | 17 | 3 | `e1ecab6985814e6b…` |

[lineage.json](lineage.json) has the full digests, a one-line reason for each version and the names of the functions.

## Check it yourself

You need a Mac with Apple silicon, Git, Make, Python 3.9+ and [elan](https://github.com/leanprover/elan) for Lean. Put both repositories side by side:

```sh
git clone https://github.com/tommac/baifai
git clone https://github.com/tommac/BAIFAIProver
cd baifai
make start              # the two programs that a build starts from
make lineage            # every version
make lineage STEP=3     # only the step from version 2 to version 3
```

The whole chain took about a minute on an Apple silicon Mac after the first build. A check that can't run is a failure, never a pass.

| Check | What it shows | What you trust |
|---|---|---|
| `record` | The files match their digests. Each entry names the digest of the one before. The listed functions are exactly the ones that differ. | Python, SHA-256 and the encoder below |
| `source` | An independent encoder turns the source into this exact binary. It shares no code with BAIFAI and runs none of it. | About 500 lines of Python: `tools/correspondence.py` in BAIFAIProver |
| `rebuild` | The previous version compiles the source to this exact binary. This version does too. | BAIFAI's own backend, which turns the compiler's binary into a program ([capture.bfc](capture.bfc)) |
| `proof` | Lean accepts a certificate that the binary's instructions are the source's instructions, and that the compiler's entry runs its four passes in order. The certificate is made again and must equal the published one. | Lean, and the [extraction scripts](../verification/README.md#evidence-and-remaining-assumptions) |

The first two need only Python and a BAIFAIProver checkout, and take a few seconds:

```sh
python3 -B lineage/lineage.py check --only record source
```

`source` is the check against a hidden change that lives only in a compiler binary and copies itself into each new version. No BAIFAI compiler takes part in it, so such a change would show up as a different binary.

## What this does not show

- **It doesn't show that a version is safe or correct.** It shows that the binary is its source and what changed. A harmful change written openly in the source would pass every check here. Read the changed functions. The entries say `"safety": "not proven"`, and the tool refuses any other value because it can't check one yet.
- **It covers the core compiler only.** Compact (`.bfc`) lowering, the command, the verifier and the native backend are outside it.
- **The digests don't prove when or by whom.** Someone could write a different chain that is consistent in itself. Compare the tip that the command prints with one from a source you trust, such as this repository's Git history.

Version 2 was the first to use a shared type pool, which version 1 can't read. For that step the types are written out in full before version 1 compiles it. The result is still the exact binary of version 2.

## Record a new version

`make rebuild` fails if the compiler differs from the newest version here. It also fails if an entry already committed was changed or removed. After an intended change to [the compiler](../compiler/compiler.bf2.json):

```sh
make rebuild                                      # ends with the lineage error
make lineage-add NOTE="what changed and why"      # runs all four checks, then records it
make rebuild
```

Commit `lineage/` together with the compiler. Nothing is recorded if a check fails. The previous version must be able to compile the new source. If it can't, record a version in between that can.

`make lineage-test` plants faults in a copy of this folder and requires the right check to notice each one.
