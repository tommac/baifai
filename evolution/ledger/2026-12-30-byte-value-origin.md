# Distinguish a written byte from a computed integer

| Observation | Proposal | Acceptance test | Status |
|---|---|---|---|
| In d1fa5b35db/145 a fold and one byte use the same 4611686018427387903. Both commands follow its local name and refuse the written byte. The generator missed this case. | Return the byte position, original binding and consuming operation in the diagnostic. Offer a checked low-byte conversion only on explicit request. Keep the full integer for every other use. | For list and list_push with outer and inner names, reject an out-of-range written byte without output. Evaluate the computed value as ff in both commands. Retain the exact fold input and compare the signed endpoints, 255 and 256. Count repair tokens. | Unsigned. The harness now checks both outcomes and keeps the original numeric value. Diagnostic work remains open. |
