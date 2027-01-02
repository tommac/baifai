Demand: builds-as-programs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep a release and its repeat-execution protocol together | The guest gained require_artifact after the 2.3.3 archives were frozen. The command first present in a 2.4.0 checkout still answered 2.3.3 while rebuilding. A correct compiler digest alone cannot distinguish these commands. | Let a build bind installer, guest command, module, guide and release checksums to one immutable release manifest. Reject an unavailable or stale checksum, mismatched version or wrong guide. Keep existing modules inspectable after failed replacement but refuse stale execution. | Unsigned. The site checks release consistency. The general manifest operation remains open. |

The private rehearsal tagged the a4b6a000 tree, identical to a85c0334. An absent checksum failed the setup check as required. A private test checksum exercised layout and examples only. With the 2.4.0 guest (SHA-256 prefix 757dadee267f) and Prover companion 60f55f6a, both layouts passed. The final rehearsal kept 111 files within 5,634,768 aligned bytes of the 5,636,096-byte budget. All three examples passed. The previous 2.3.2 snapshot needs 47 single-request updates plus four larger image changes. A preview grants no publication authority.

Separate controls rejected changed installer checksums, guide bytes, release tags, download versions, stale-workspace instructions and proof counts. The guest passed 78 replacement, execution, recovery and isolation checks. A pinned load, fork and run also matched the documented replies. A rejected parsed replacement blocks execution. A missing or invalid reply gives no such assurance.

The two website-only diffs against a4b6a000 measured 6,307 and 6,358 visible `o200k_base` tokens. The refused check logged 417, the first combined and standalone rehearsals 349 and 284, and the revised combined rehearsal 349. Demand write and check each logged 61, including the budget control. Provider totals unavailable.

Repeating both private rehearsals with the checksum-list pin for GitHub draft 507235894 passed. Both rejected a one-digit checksum change and the other five drift controls. The pinned website diff measured 6,406 visible `o200k_base` tokens. The combined and standalone logs used 348 and 284. These checks cover the generated files only. Publication and live reads are separate.
