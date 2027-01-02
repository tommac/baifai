Demand: builds-as-programs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind a guide and installer to the same release before transfer | An isolated preview of 8b79410f with a private v2.3.2 marker emitted the intended guide alongside a 2.3.0 installer. The 5f1fd771 site repair fit the reserve but still allowed a 2.3.1 installer with the new guide. | Give BAIFAI a pure operation to compare two content-addressed manifests under external release and transfer constraints. Require one identity for the guide, installer and authenticated checksum list. Reject the two stale installers, an absent checksum and one byte over the allowed total. Preserve the independent 2.2.0 practice kit. Report only changed files that exceed the single-request limit. | Unsigned proposal. The static test rejected the pending checksum. Language operation, final checksum and actual deployment remain open. |

The v2.3.0 site used 5,606,112 aligned bytes with companion 60f55f6a. Current site sources with the old guide used 5,637,152 bytes. With the new guide they used 5,660,984 bytes. Both failed the 5,636,096-byte limit including reserve. Sharing two icons passed at 5,628,040 bytes and 113 files. Reusing the 5f1fd771 fix alone passed at 5,627,384 bytes and 111 files with guest command 82d3cc471705. All three guide assets fit the uploader. Relative to the tagged 2.3.0 build, agents/catalog.json, llms-full.txt, search.json and prover/reader/index.html changed and each exceeded 129,008 bytes. The larger library.json did not change. This comparison says nothing about the live machine.

Visible o200k_base token counts for the first icon patch and installer template were 2,079 and 2,499. The baseline, old guide, failed new guide and icon preview logs used 317, 453, 455 and 342. The 5f1fd771 site patch used 4,120 and its preview log 341. The pending installer delta used 2,822 and the combined site patch 4,151. The latter two overlap. Provider totals are unavailable.

GitHub's Linux check on db2514a1 measured 5,637,488 bytes for the base site with
the published 2.3.1 guide, 1,392 over the allowed size. Replaying the same
check locally with the 252969a8 repair used 5,603,880 bytes. The release
build keeps the published installer until new archive checksums exist.
The full preview with the draft 2.3.2 checksums used 5,627,384 bytes. The
offline image built with 207 catalog documents. Unicorn failed during
CPU initialization and the hypervisor could not allocate shared memory.
Neither attempt reached the website, so neither establishes boot or live
deployment. Keep the storage and transfer limits unchanged.

After publication, the v2.3.2 tag resolved to 40df4c39 and both downloads
matched the published SHA256SUMS. The installer and three indexes now pin
that file at 4d24c3440b14c2dc72e15dfcb64e9412d0d9caa0348cbf0150eea73e35083382.
The offline check passed with 1,105 library programs, a byte-identical
guide and 111 files using 5,627,384 aligned bytes. The final image and
disk built. Unicorn stopped while registering an ARM64 hook and the
hypervisor was denied shared memory before boot. The live guide check
could not resolve GitHub. Boot and deployment remain unverified.
The final website diff used 2,907 visible o200k_base tokens. The passing
site log used 340 and the failed live check used 53. Provider totals
are unavailable.
