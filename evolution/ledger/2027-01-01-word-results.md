Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check exact results of the word schedule and block compression | Strict termination still accepts a changed round constant, a changed mask operation and an incorrect rotation count. The guest rejected each under the same expected answer. | Add a native fold equation for masked word arithmetic, with explicit rotation distance, key table, block stride, state ordering and final byte order. Require the 64-word schedule and standard digest of the three bytes 616263. Reject all three changes. | Unsigned. [Functional test](../../tests/self_proof_words.py) passed three guest checks, rejected three incorrect implementations and replayed ten kernel claims. Native contracts remain open. |

The inspected image commits to every branch and all constants. The arithmetic extractor and the reduction of the two fixed-count loops and the aligned block loop to walks are trusted, using the separately checked padding and stride conditions. The proof compares the projected walks to left folds over independent ranges, including all initial and round constants, offsets, lookup defaults, word masking and output order. It assumes the shared padding and big-endian encoding meanings, VM arithmetic and representable sizes. This checks conformance only. It says nothing about cryptographic strength or native execution.

The first kernel run used an unavailable rewrite. The second exceeded the heartbeat budget. Factoring the four-addend identity into an independent lemma passed within the same limit. The three visible harness logs measured 994, 704 and 600 o200k_base tokens. The harness and generated test measured 3,854 and 5,191. Provider totals unavailable.
