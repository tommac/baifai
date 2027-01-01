Demand: requirements-stay

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep a tested name on the code that was tested | The public 2.3.0 accepted four edits under one approved policy that made `fee` return 0. Each reply had `success: true`, the unchanged `policy_sha256` and the approved test `bill(3) == 250` as passed, because `bill` still had the old `fee`. Policy version 2 refuses all four, in both pin modes where both apply, and accepts four honest edits of a helper or an entry. | Let an approved test follow an honest edit of what it reaches through another function: identify such a caller by its code with the entry left open, so that `bill` keeps its identity when only `fee` changes inside it. Test: an equivalent `fee` is accepted under `--edit-entry fee` with a test that calls only `bill`, and all refusals of `tests/guarantee_callers.py` stay. | Repaired on this branch. The proposal is open. Unsigned. |

## How a passed test said nothing

A caller holds the content id of what it calls. A test therefore shows which code ran, and not which name that code has after the edit. The policy digest of version 1 bound the tests and the contracts by content id, and no names. Four ways led past it, all reproduced with the 2.3.0 download for Macs (`fee` has a postcondition that 0 also meets):

1. `upsert` of `fee` with `preserve_old_callers: true`. The only sign was `"unread": ["fee.$0"]`.
2. `upsert` of `fee_new`, `set_alias` of `fee` to it, `remove_alias` of `fee_new`. No flag is needed.
3. Two functions with the same code in the approved base. One `upsert_batch` changes `fee` and lets `bill` call the other one. `bill` keeps its content id.
4. The edit of 1 or 2 without a pin, then an empty transaction with `--require-policy`.

## What is refused now

- `preserve_old_callers: true` under a pin: `E_POLICY_CALLERS`.
- Any result in which a name that a test or a contract reached no longer means the code that they reach: `E_CHANGED_NAMES` with the name.
- A base whose names differ from the approved ones, where the tests or contracts reach them without the entry's name: `E_POLICY_MISMATCH`. The digest of version 2 binds these names.

The approvals of version 1 no longer match and have to be enrolled again. That is intended: they never said anything about names.

## The boundary

Names that the tests reach only through the entry are compared with the base of each edit and aren't part of the digest, because an honest edit may change, add and drop such helpers. So a base that was edited without a pin can hold such a helper with code that no test ran. An operator who needs more compares `base_sha256` with the preceding `artifact_sha256`. Code that no test reaches stays unmentioned, as before.

Two approved functions with the same code can't be told apart. If a test reaches them and one of them changes, the edit is refused although it may be honest. Version 1 digests were computed independently from what 2.3.0 shows of a module, and the same script gives the fixed version 2 digest of `tests/guarantee_continuity.py`. It wasn't taken from the command under test.
