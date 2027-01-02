# Check release identity before a long build

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Separate a new guest request field from the previous draft | Version 2.3.3 and its checked archives were already bound to 81a809ac. The optional field belongs in 2.4.0. | Have the BAIFAI build check the version, guide links, optional fields, release decisions and previous release identity together before packaging. Reject duplicate tags and mismatched pins. Test a stale draft and a valid next minor without changing permissions. | Unsigned proposal. Existing version, archive and gate checks remain in effect. |

Demand: builds-as-programs

Release preparation took 7131 visible o200k_base diff tokens before this count, including context and transferred decisions. Provider totals unknown. No new BAIFAI source tokens required of users.
