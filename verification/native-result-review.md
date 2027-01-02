# Independent review of embedded compiler results

These findings apply to the two development images below. Separate AI
reviewers compared the added statements with the [earlier 182-function
review](guarded-result-review.md) and checked their dependencies. The
review grants no operator authority.

| Edition | SHA-256 of the uncertified program | Native postconditions | Self-build |
|---|---|---:|---|
| Native results | `b927650df1a9d64d3a3b3f87133d1430785f19e9c291a45872d28142f8883a3a` | 28 | Identical bytes |
| Append proposal | `3a7b14341ef2120805c944d808bbe2c280b6ad68bd77359bab144bab804091db` | 29 | Exceeded 8,192 MiB |

All 28 common postconditions have matching node IDs in the two images.
Their callers can have different IDs. The [replay](../tests/result_contracts.py)
checks each edition separately against its source and strict companion.
For the exact per-function identities, solvers, absent declarations and
negative outcomes, read `member_checked.native_contracts` in the JSON from
`make self-proof-lean`. A solver name beginning with `native-` identifies a
guest proof method. It makes no statement about generated machine code.

## Decisions

A local statement specifies a result in terms of the typed primitives.
A composition requires the stated helper results. A partial statement
establishes only the identified part of a larger requirement. Input
validity, termination, effects and resource bounds require their own
evidence. Each row names the property the review accepts.

| Declaration | Scope | Accepted result and remaining assumptions |
|---|---|---|
| `bf.opcode_arity_map` | Local | Exactly the fixed 53 arities in the wire oracle. |
| `wire.opcode_table` | Local | Exactly 65 entries including the three spellings of opcode 96. |
| `type_pool.init` | Local | Five primitive entries in tag order and their exact inverse index. |
| `vm.arena_init` | Local | Unit, false and true, in order with all other payload fields empty. |
| `ir.bool_u` | Local | Read the selected Boolean, defaulting to false. |
| `ir.op_u` | Local | Read the selected operand, defaulting to the pair of zeroes. |
| `ir.map_bytes_i64_get` | Local | Return the value or −1 on an absent byte key. |
| `ir.map_i64_i64_get` | Local | Return the value or −1 on an absent integer key. |
| `ir.map_str_i64_get` | Local | Return the value or −1 on an absent string key. |
| `sha256.word_u` | Local | Return the selected word or zero out of range. |
| `vm.opt_i64_u` | Local | Preserve a selected optional integer and return none out of range. |
| `bin.hex_nibble` | Local | Decode precisely ASCII 0–9, A–F and a–f. Reject the rest. |
| `vm.add_contract_depth` | Local | Wrapping increment of field 3 by the supplied delta, preserving all other fields. |
| `vm.add_depth` | Local | Wrapping increment of field 10 by the supplied delta, preserving all other fields. Neither increment establishes the caller's depth limit. |
| `bin.raw_str` | Composition | Frame the UTF-8 bytes with `bin.raw_bytes`. |
| `bin.raw_bytes` | Composition | Prefix the payload with its encoded length. Requires the ULEB helper's low-32-bit convention. |
| `bin.u16_le` | Composition | Concatenate the two low octets in low-to-high order using `bin.u8`. |
| `sha256.rotr32` | Local | Mask to a low word and use two modulo-64 shifts. Only the intended counts are ordinary 32-bit rotations. |
| `vm.set_arena` | Local | Replace only field zero of the state. |
| `vm.alloc_val` | Local | Return the old length and the complete arena with the supplied value appended. |
| `vm.alloc_i64` | Composition | Append a tag-2 integer through `vm.alloc_val`. |
| `vm.alloc_bytes` | Composition | Append tag 3 with the supplied bytes. |
| `vm.alloc_str` | Composition | Append tag 4 with the supplied string. |
| `vm.alloc_sum` | Composition | Append tag 6 with the supplied constructor and singleton payload handle. |
| `vm.alloc_list` | Composition | Append tag 7 with the supplied sequence of handles. |
| `vm.alloc_map` | Composition | Append tag 8 preserving the supplied pair order. |
| `wire.parse_type` | Composition | Start the walker with budget equal to the arena length and an empty visited map. Requires the walker's parsing result. |
| `wire.parse_type_walk` | Partial | Refuse a nonpositive remaining budget. The native statement leaves successful parsing, cycle checks and child results open. |
| `json.push_node` | Local, append proposal only | Return the old index and extend the existing cells by all five fields of the new cell. The memory failure blocks a self-build claim. |

All six allocation wrappers use the exact append and clear unused fields.
They do not validate child handles, sort or deduplicate maps. The sentinel
−1 cannot distinguish absence from a stored −1. The contracts specify the
returned value, with callers responsible for any stronger interpretation.

## Regression checks

The two negative builds use 26 and 27 faulty copies, one per new result.
They retain the original callees and postconditions. Each faulty copy
must have a counterexample to its own postcondition. The two inherited
traversal requirements retain their earlier controls.

The [independent replay](../tests/result_translation.py) checks three
particular translations. The [interpreter evidence](loaded/VM.md) has
separate assumptions. Neither extends these decisions to all uses of the
compiler or to the executing native backend.
