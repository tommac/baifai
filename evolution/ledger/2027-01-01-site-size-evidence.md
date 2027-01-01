Demand: builds-as-programs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Publish a checked installer and guide within a fixed image | The 2.3.1 preview with the pinned companion needed 5,661,984 bytes. The first markup change still needed 5,636,632. Removing unused class attributes too left 5,626,704 bytes and 111 files. | Allow a BAIFAI build result to prove its rounded size and stable output names while tying the installer to its release. Reject a stale checksum list, a moved library anchor or a byte over the reserve. Require all 1,105 programs and the same search data. | Tested locally with and without the companion. The language rule and deployment are open. Unsigned. |

This is a site build check. It assumes the stated Adamant image capacity, eight-byte allocation and 524,288-byte reserve. The test compared each program page against the original after only the two intended markup substitutions. The two search indexes, library JSON, agent catalog, full text and guide were unchanged by the size repair. The release archives and their signed provenance are separate evidence. The code library challenge retains its independent 2.2.0 requirement.

The website diff used 4,120 visible o200k_base tokens. The four check transcripts used 444, 444, 339 and 275 in order. Provider totals are unavailable.
