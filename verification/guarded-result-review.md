# Independent result review of the guarded compiler

A separate AI reviewer examined the result statements and their boundaries at revision `8230a5ba7add07b5675ab52a1e525e63b9c77874` on January 1, 2027. This review is independent of the equation authors. It carries no operator signature, role as a trust root or authority to install the candidate. It does not represent independent human replication.

The 182 guarded functions have 182 external result equations in the Lean run. The per-node comparison found 154 unchanged nodes and 28 with fresh evidence. Of those 28, 26 lacked evidence on the pinned guest or are new. Two already had evidence under other identities. Four constant results use the guest’s exhaustive zero-argument check. The two in-image postconditions cover parser delegation and exhausted budget. The other 180 functions still need in-image result declarations.

I compared the test specifications and theorem conclusions with the [language](../docs/LANGUAGE.md), [binary format](../docs/BINARY.md), [self-hosting contract](../docs/SELF_HOSTING.md) and [proof boundaries](../docs/VERIFICATION.md). For internal helpers with no published contract, I checked the operation implied by its consumer, including default values, branch order, error propagation and state updates. A helper’s local equation can be adequate even when its caller still needs a proof. The judgments below address the stated subproblem only.

| Disposition | Functions | Judgment |
|---|---:|---|
| Local | 76 | The projected result addresses the indicated operation under its representation and primitive assumptions. |
| Composed | 77 | The statement specifies how other results are combined. Credit depends on the exact reader, ordered keys, recursive solutions or other named operations. |
| Open | 29 | A specific additional property or mismatch prevents using the equation as the full requirement at this boundary. |

Every row depends on faithful inspection, typed SSA translation and the stated primitive semantics. Sequence lengths and positions must satisfy each theorem’s representability assumptions. Word operations wrap unless checked. Projected calls can be arbitrary functions shared on both sides of an equality. Identical symbolic calls do not establish their behavior on a concrete machine. This review gives no blanket approval to any of the three groups. No row alone proves VM or native refinement, resource sufficiency, total compiler correctness or cryptographic security.

## Findings that change what callers can claim

1. **Input validation.** The driver enforces requirements that the guarded export alone cannot establish. I called `selfhost.compile_wire_to_bf` directly and compared the results with `self-build` using the same image and the [entry fixture](../tests/self_proof_pipeline.py). The guest accepted a repeated version, an unrecognized module field, a second spelling of a declaration name, an extra declaration field, a leading zero, a raw newline in the name and mocks on a function. The driver refused each malformed source, with and without its second assembler. Valid source compiled to the expected 160 bytes. The [review tests](../tests/guarded_review.py) distinguish the driver refusals from raw-export observations. Certifying the export requires its own validation or a proved prevalidation boundary extending all the way to the caller.
2. **Binary identity.** The [module identity equation](../tests/self_proof_module_checks.py) verifies the listed siblings and their common IDs. It does not explicitly require membership of the current node key in that list. The [binary reader](../tests/self_proof_binary.py) delegates the identity check. Require a membership theorem before relying on this composition for the full binary rule. The guarded reader also rejects the total-claim header flag. Its input profile differs from the release loader’s.
3. **Graph properties.** Queue exhaustion, low-link transitions and repeated dominance and color passes describe algorithms. Correct reachability, maximal components, dominance and independence of declaration order need separate proofs against mathematical specifications.
4. **Resource and effect accounting.** The guest tick equation increments a signed word before comparing it to its cap. An increment at the largest signed value would wrap in the equation. This observation makes no assertion that such a state is reachable. The test runner’s error tuple uses zero counters. Actual failure cost, nested calls, permissions and effect traces must be related to an independently defined runtime trace.

## Replay and scope

[The review test](../tests/guarded_review.py) binds the names and decisions below to the exact guarded program, the sorted name-to-node map and the sources of the cited equations. Missing names, repeated rows, a changed node, a changed finding and stale proof sources must fail. A new edition needs fresh review. A fast run checks identity and source controls. Only the Lean run checks the full set of external equations. This repository-local evidence cannot substitute for the operator’s external pin.

| Subject | SHA-256 or program ID |
|---|---|
| Guarded source | `dc177a303c13317dcf7b2777a3f433aacd659b621e124fdc1e92e9bd9e5bafb5` |
| Guarded image | `2c6891f4e08dde0219fa41fe6382aae36cfc63efde109b87a1724236e451b53d` |
| Guarded program | `09a7e0171f8f41f0d7300ca2ff0a939b6a7c1c4d96eed39cba23231abbcbbaf2` |
| Name-to-node map | `9aa544fd220d576b73629d0966ad257957503d6295894b5befb025ee2cb196cf` |
| Guest command used in this review | `5065828b3026e49001007f5b8c3ec35c37fc63343e59df7ec30efc01ed5ac92f` |

## Function decisions

### bf

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `bf.collect_region_pools` | [assembly](../tests/self_proof_assembly.py) | Composed | Preserve absent pools. Fold parameter and instruction types, constants, trap text and the hole flag in block order. |
| `bf.decode_branch_target` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Read a ULEB destination and counted operands. Keep the final cursor or first error. |
| `bf.decode_inst` | [pipeline](../tests/self_proof_pipeline.py) | Composed | Decode destination and opcode, select payload and operand readers by tag, return the entire instruction and next cursor. |
| `bf.decode_mocks` | [binary](../tests/self_proof_binary.py) | Composed | Decode clock and random sequences, then file and network maps. Require valid pool references and first-error ordering. |
| `bf.decode_module` | [binary](../tests/self_proof_binary.py) | Open | Verify header, length, payload digest, section order, references, partial flag and hashes. The guarded header rejects flag 4. The complete v2 certificate and size policy needs a separate proof. |
| `bf.decode_n_operands` | [traversals](../tests/self_proof_traversals.py) | Composed | Decode max(count, 0) operands in sequence. Preserve exact cursor and first failure. |
| `bf.decode_operand` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Distinguish unit, both booleans, signed literal, return and indexed operands. Reject unknown tags. |
| `bf.decode_operands` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Read the ULEB count before reading exactly that many operands. |
| `bf.decode_opt_region` | [region_reader](../tests/self_proof_region_reader.py) | Composed | Preserve absence, block metadata, instructions, five terminator cases and cursor. Requires the component readers. |
| `bf.encode_module` | [assembly](../tests/self_proof_assembly.py) | Open | Fold pools and ordered sections, then header, length and payload digest. Prove key order, representable lengths and decoding equivalence separately. |
| `bf.inst_bytes` | [formats](../tests/self_proof_formats.py) | Composed | Prefix register and opcode. Select binary pool references, call payload and arity-specific operand encoding. |
| `bf.intern_type` | [compiler_types](../tests/self_proof_compiler_types.py) | Composed | Reuse a cached reference or intern earlier children before appending their parent. Non-earlier children become zero. Recursive calls are parameters. |
| `bf.mocks_bytes` | [sections](../tests/self_proof_sections.py) | Composed | Encode optional sequences and mock maps via string and byte pool references in key order. |
| `bf.opcode_arity_map` | [constants](../tests/self_proof_constants.py) | Local | Match the complete fixed arity map on the only input. Check additions against the opcode table separately. |
| `bf.operand_bytes` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Encode unit, truth values, signed integers, return and references with their binary tags and widths. |
| `bf.operands_bytes` | [traversals](../tests/self_proof_traversals.py) | Composed | Prefix the ULEB count and concatenate each operand encoding in order. |
| `bf.opt_region_bytes` | [sections](../tests/self_proof_sections.py) | Composed | Encode absence or the ordered binary blocks with parameter references, loop metadata, instructions and terminators. |
| `bf.read_type_ref` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Reject a missing decoded index. Otherwise return the mapped type and cursor. |

### bin

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `bin.byte_u` | [lean](../tests/self_proof_lean.py) | Local | Return the selected unsigned byte or zero on an absent read. |
| `bin.bytes_lt` | [traversals](../tests/self_proof_traversals.py) | Composed | Compare the first unequal bytes, breaking a shared prefix by length. |
| `bin.bytes_to_hex` | [traversals](../tests/self_proof_traversals.py) | Composed | Append high then low lowercase hex digits for each byte. UTF-8 conversion and byte reads remain shared. |
| `bin.hex_nibble` | [results](../tests/self_proof_results.py) | Local | Accept exactly ASCII 0–9, a–f and A–F with values 0 through 15. |
| `bin.hex_to_bytes` | [conversions](../tests/self_proof_conversions.py) | Local | Require an even UTF-8 byte length and valid hex pairs. Return ordered bytes or the specified error. |
| `bin.i64_le` | [bytes](../tests/self_proof_bytes.py) | Local | Emit all eight low bytes in ascending significance, including signed two’s-complement inputs. |
| `bin.i64_to_str` | [conversions](../tests/self_proof_conversions.py) | Local | Emit signed decimal without padding, including zero and the minimum signed value. |
| `bin.len_u32_bytes` | [bytes](../tests/self_proof_bytes.py) | Local | Prefix the payload with a four-byte little-endian length reduced modulo 2^32. |
| `bin.parse_u32_bytes` | [traversals](../tests/self_proof_traversals.py) | Composed | Require a nonempty decimal suffix, reject nondigits and values above 4294967295. |
| `bin.raw_bytes` | [bytes](../tests/self_proof_bytes.py) | Local | Prefix original bytes with the ULEB length reduced modulo 2^32. |
| `bin.raw_str` | [bytes](../tests/self_proof_bytes.py) | Local | Apply raw byte framing to UTF-8 bytes, counting bytes rather than characters. |
| `bin.read_i64_le` | [widths](../tests/self_proof_widths.py) | Local | Require all eight bytes in range before success. Combine the two little-endian halves and advance eight. |
| `bin.read_raw_bytes` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Read the unsigned length then exactly that slice, propagating either failure. |
| `bin.read_raw_str` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Read a framed byte string, then require valid UTF-8 and preserve the next cursor. |
| `bin.read_sleb64` | [decoding](../tests/self_proof_decoding.py) | Composed | Consume up to ten groups with sign extension, overflow and termination checks. Assumes the byte reader. |
| `bin.read_slice` | [results](../tests/self_proof_results.py) | Local | Return the half-open slice and end cursor if its signed endpoints are valid. Otherwise report EOF. |
| `bin.read_u16_le` | [widths](../tests/self_proof_widths.py) | Local | Test remaining space before adding two. Return two little-endian bytes and next position or EOF. |
| `bin.read_u32_be_u` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Combine four big-endian byte lookups with zero defaults. No success flag or range guarantee. |
| `bin.read_u32_le` | [widths](../tests/self_proof_widths.py) | Local | Combine two guarded little-endian halves, requiring all four bytes and returning the exact cursor. |
| `bin.read_u8` | [results](../tests/self_proof_results.py) | Local | Return one present byte and next cursor, otherwise unexpected EOF. |
| `bin.read_uleb128` | [decoding](../tests/self_proof_decoding.py) | Composed | Decode up to five groups, limiting the high payload to four bits. No shortest-encoding guarantee. |
| `bin.sleb64` | [sleb](../tests/self_proof_sleb.py) | Local | Emit signed seven-bit groups until the sign-stable endpoint. The mathematical signed reader recovers the input. |
| `bin.slice_u` | [results](../tests/self_proof_results.py) | Local | Return the requested half-open byte interval or empty bytes on invalid bounds. |
| `bin.u16_le` | [bytes](../tests/self_proof_bytes.py) | Local | Emit the low two bytes least significant first. |
| `bin.u32_be` | [bytes](../tests/self_proof_bytes.py) | Local | Emit the low four bytes most significant first. |
| `bin.u32_le` | [bytes](../tests/self_proof_bytes.py) | Local | Emit the low four bytes least significant first. |
| `bin.u64_be` | [bytes](../tests/self_proof_bytes.py) | Local | Emit all eight bytes most significant first. |
| `bin.u8` | [bytes](../tests/self_proof_bytes.py) | Local | Emit only the low eight bits. |
| `bin.uleb128` | [bytes](../tests/self_proof_bytes.py) | Local | Emit unsigned seven-bit groups for the low 32 bits, with continuation flags on all nonfinal groups. |

### check

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `check.boollist_u` | [results](../tests/self_proof_results.py) | Local | Return the selected boolean row or an empty row. |
| `check.build_type_index` | [traversals](../tests/self_proof_traversals.py) | Composed | Fold type entries to their indices. Later writes win if a key repeats. |
| `check.can_reach_dag` | [graphs](../tests/self_proof_graphs.py) | Open | Visit the eligible successor queue, skipping excluded edges. A finite traversal equation still needs an all-path reachability theorem. |
| `check.check_branch_edge` | [graphs](../tests/self_proof_graphs.py) | Composed | Check target bounds, cycle policy, optional payload slot, argument count and types. Requires the supplied graph predicates. |
| `check.check_inst` | [checker_results](../tests/self_proof_checker_results.py) | Open | Check opcode-specific types, effects and registrations or the prescribed diagnostic. Type safety of actual instruction execution remains separate. |
| `check.check_module` | [module_checks](../tests/self_proof_module_checks.py) | Open | Build indices, dependency components and recursion flags, then check nodes and return the program ID. Acceptance still needs semantic soundness. |
| `check.check_node` | [module_checks](../tests/self_proof_module_checks.py) | Composed | Check test shape and recursion, run pure measure and contract checks before the body, then enforce declared or mocked effects. |
| `check.check_region` | [checker_results](../tests/self_proof_checker_results.py) | Open | Collect definitions, apply dominator and edge checks, and accumulate types and effects. Requires independently correct dominance and instruction checks. |
| `check.collect_region_deps` | [modules](../tests/self_proof_modules.py) | Composed | Append resolved call indices, preserving the recursive-call indicator across all blocks. |
| `check.compute_dominators` | [graphs](../tests/self_proof_graphs.py) | Open | Construct reachability and dominance rows by bounded sweeps. No theorem equates the result to domination on all paths. |
| `check.expect_operand` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Propagate lookup errors, otherwise accept exactly the requested operand type. |
| `check.resolve_operand` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Resolve literals, parameters, post-only return, block parameters and dominated registers. Assumes the supplied dominance row. |
| `check.set_boollist_u` | [results](../tests/self_proof_results.py) | Local | Replace only an in-range boolean row. Keep the entire list on failure. |
| `check.set_i64list_u` | [results](../tests/self_proof_results.py) | Local | Replace only an in-range integer row. Keep the entire list on failure. |
| `check.term_targets` | [results](../tests/self_proof_results.py) | Local | Return branch destinations only for terminator tags 1 through 3. |

### hash

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `hash.canonical_node_bytes` | [formats](../tests/self_proof_formats.py) | Composed | Encode the structural prefix, kind, types, effects, four regions and mocks. Metadata outside that layout is excluded. |
| `hash.collect_region_aliases` | [modules](../tests/self_proof_modules.py) | Composed | Extend the supplied set with alias calls only, preserving the set on an absent region. |
| `hash.inst_bytes` | [formats](../tests/self_proof_formats.py) | Composed | Use the structural widths, literal payloads and type encodings for each opcode and its operands. |
| `hash.integrate_wire_doc` | [integrate](../tests/self_proof_integrate.py) | Open | Check duplicate bindings, construct dependency components and resolve names and identities. This needs separate graph correctness and order-independence proofs. |
| `hash.mocks_bytes` | [sections](../tests/self_proof_sections.py) | Composed | Frame optional sequences and mock entries using the canonical format and supplied key order. |
| `hash.operand_bytes` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Emit the tag alone for unit or return, then a byte, i64 or u32 payload as appropriate for other tags. |
| `hash.operands_bytes` | [traversals](../tests/self_proof_traversals.py) | Composed | Prefix the little-endian u32 count and append structural encodings in operand order. |
| `hash.opt_operand_bytes` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Distinguish absence from a present structural operand and include its bytes exactly once. |
| `hash.opt_region_bytes` | [modules](../tests/self_proof_modules.py) | Composed | Distinguish absence from a canonicalized region. Fold types, flags, annotations, instructions and terminators in block order. |
| `hash.program_id` | [modules](../tests/self_proof_modules.py) | Composed | Combine the program prefix, counted IDs and counted alias bindings before digest and hex conversion. Assumes canonical key order. |
| `hash.refine_scc` | [components](../tests/self_proof_components.py) | Open | Recompute component keys and colors for bounded passes. No proof that reordering equivalent inputs yields the same identities. |
| `hash.resolve_node_regions` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Resolve four regions in stored order, preserving every other node field or the first error. |
| `hash.resolve_opt_region` | [compiler_types](../tests/self_proof_compiler_types.py) | Composed | Resolve symbol calls to self, local or external targets, fail unknown aliases and canonicalize a present region. |
| `hash.scc_colors` | [components](../tests/self_proof_components.py) | Composed | Assign component colors by consecutive keys and return the table and count. Requires the chosen key ordering. |
| `hash.scc_node_ids` | [modules](../tests/self_proof_modules.py) | Composed | Frame each canonical member in group order, then derive one result per index with the separate member prefix. |
| `hash.standalone_node_id` | [modules](../tests/self_proof_modules.py) | Composed | Apply the standalone node prefix and digest to the canonical node encoding. |
| `hash.tarjan_sccs` | [tarjan](../tests/self_proof_tarjan.py) | Open | Match bounded depth-first traversal, low links and component emission. Prove maximal mutual reachability separately. |
| `hash.term_bytes` | [formats](../tests/self_proof_formats.py) | Composed | Select terminator-specific operands, destinations, branch arguments and trap text using the structural layout. |
| `hash.ty_bytes` | [compiler_types](../tests/self_proof_compiler_types.py) | Composed | Encode a type and its ordered earlier children. Invalid child links use zero. Recursive encoding remains a parameter. |
| `hash.verify_module_hashes` | [module_checks](../tests/self_proof_module_checks.py) | Open | Recompute standalone IDs and listed sibling IDs. The equation lacks the explicit current-key membership obligation from the binary specification. |

### ir

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `ir.block_u` | [results](../tests/self_proof_results.py) | Local | Return the selected block or the empty block with no loop annotations and default terminator. |
| `ir.bool_u` | [results](../tests/self_proof_results.py) | Local | Return the selected boolean or false. |
| `ir.brt_u` | [results](../tests/self_proof_results.py) | Local | Return the selected target or block zero with no arguments. |
| `ir.bytes_u` | [results](../tests/self_proof_results.py) | Local | Return the selected byte sequence or empty bytes. |
| `ir.canonicalize_opt_region` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Preserve absence. Apply the renumbering operation to a present region. |
| `ir.canonicalize_region` | [compiler_types](../tests/self_proof_compiler_types.py) | Open | Number destinations in order, remap uses and fall back to the original region on duplicate or unresolved references. Semantic preservation needs a separate argument. |
| `ir.i64list_u` | [results](../tests/self_proof_results.py) | Local | Return the selected integer row or an empty row. |
| `ir.inst_u` | [results](../tests/self_proof_results.py) | Local | Return the selected instruction or the default opcode 3 record with empty payloads and zero indices. |
| `ir.map_bytes_i64_get` | [lean](../tests/self_proof_lean.py) | Local | Return the integer under the byte key or −1 if absent. |
| `ir.map_i64_i64_get` | [lean](../tests/self_proof_lean.py) | Local | Return the integer under the integer key or −1 if absent. |
| `ir.map_str_i64_get` | [lean](../tests/self_proof_lean.py) | Local | Return the integer under the string key or −1 if absent. |
| `ir.node_u` | [results](../tests/self_proof_results.py) | Local | Return the selected declaration or the default test-kind declaration with absent regions and empty mocks. |
| `ir.op_u` | [results](../tests/self_proof_results.py) | Local | Return the selected operand or the pair (0, 0). |
| `ir.region_has_holes` | [modules](../tests/self_proof_modules.py) | Composed | Report whether a present block contains opcode 127. Absence yields false. |
| `ir.remap_op` | [remap](../tests/self_proof_remap.py) | Local | Rewrite register operands only for a nonnegative lookup. Preserve unmapped values and flag unsuccessful rewrites. |
| `ir.remap_ops` | [remap](../tests/self_proof_remap.py) | Local | Return all remapped operands in order and the conjunction of their success flags, including empty input. |
| `ir.remap_opt_op` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Preserve absent operands as successful. Otherwise keep both the remapped operand and its flag. |
| `ir.remap_term` | [traversals](../tests/self_proof_traversals.py) | Composed | Remap applicable main operands and every branch argument. Preserve destinations and combine all flags. |
| `ir.set_bool_u` | [results](../tests/self_proof_results.py) | Local | Replace the selected boolean. Preserve all entries for an invalid index. |
| `ir.set_bytes_u` | [results](../tests/self_proof_results.py) | Local | Replace the selected byte sequence. Preserve all entries for an invalid index. |
| `ir.set_i64_u` | [results](../tests/self_proof_results.py) | Local | Replace the selected integer. Preserve all entries for an invalid index. |
| `ir.set_node_u` | [results](../tests/self_proof_results.py) | Local | Replace the selected node. Preserve all entries for an invalid index. |
| `ir.str_u` | [results](../tests/self_proof_results.py) | Local | Return the selected string or the empty string. |
| `ir.type_entry_u` | [results](../tests/self_proof_results.py) | Local | Return the selected type entry or tag zero without children. |

### json

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `json.node_u` | [results](../tests/self_proof_results.py) | Local | Return the selected JSON cell or a null cell with empty fields. |
| `json.parse` | [decimal](../tests/self_proof_decimal.py) | Open | Parse one value and permit only trailing whitespace. Exact framing alone does not enforce the public JSON grammar. |
| `json.parse_int` | [decimal](../tests/self_proof_decimal.py) | Open | Accumulate signed decimal digits with distinct positive and negative bounds and the exact stopping cursor. Leading-zero rejection is outside the equation. |
| `json.parse_string` | [scanner](../tests/self_proof_scanner.py) | Open | Match escapes, UTF-8 conversion, cursor and error ordering. The raw control-character example shows why stricter lexical validation is needed. |
| `json.parse_value` | [json_values](../tests/self_proof_json_values.py) | Open | Recursively append child cells before parents and preserve the final cursor. Duplicate object keys overwrite earlier entries. |
| `json.push_node` | [results](../tests/self_proof_results.py) | Local | Return the prior length as index and append exactly the supplied five fields. |
| `json.skip_ws` | [traversals](../tests/self_proof_traversals.py) | Composed | Skip only space, tab, carriage return and newline. Stop at the first other byte or end. |
| `json.utf8_encode_bmp` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Emit one, two or three bytes by the code-unit thresholds. Valid Unicode scalar input is a separate caller condition. |

### selfhost

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `selfhost.check_bf` | [pipeline](../tests/self_proof_pipeline.py) | Open | Decode then check the module, propagating the first error. This requires complete loader and checker acceptance specifications. |
| `selfhost.compile_wire_to_bf` | [pipeline](../tests/self_proof_pipeline.py) | Open | Compose document parsing, linking, checking and encoding. Raw execution accepts examples the driver correctly refuses. |
| `selfhost.roundtrip_bf` | [pipeline](../tests/self_proof_pipeline.py) | Open | Decode then re-encode on success. This equation does not establish byte identity on every canonical input. |
| `selfhost.run_bf_tests` | [pipeline](../tests/self_proof_pipeline.py) | Open | Decode and check before dispatching tests with the supplied controls. Equality with concrete execution remains open. |

### sha256

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `sha256.digest` | [words](../tests/self_proof_words.py) | Composed | Fold padded blocks through the specified schedule, round constants and state update. Return big-endian output under shared framing operations. |
| `sha256.pad` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Append 0x80 and zeros to align the length field, then the low 64 bits of the bit length in big-endian order. |
| `sha256.rotr32` | [words](../tests/self_proof_words.py) | Local | Mask the input to 32 bits and apply the two specified modulo-64 shifts. The usual rotate interpretation requires the intended count range. |
| `sha256.schedule` | [words](../tests/self_proof_words.py) | Local | Load sixteen big-endian words and extend the schedule by the specified recurrence with 32-bit truncation. |
| `sha256.word_u` | [lean](../tests/self_proof_lean.py) | Local | Return the selected word or zero on an absent read. |

### type_pool

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `type_pool.init` | [constants](../tests/self_proof_constants.py) | Local | Return five primitive entries in tag order and the exact inverse index. |
| `type_pool.intern` | [dispatch](../tests/self_proof_dispatch.py) | Local | Normalize empty tuples to unit. Reuse a present ID or append the entry and map it to its previous list length. |

### vm

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `vm.add_contract_depth` | [results](../tests/self_proof_results.py) | Local | Add the signed word delta to the contract depth only. This is wrapping arithmetic. |
| `vm.add_depth` | [results](../tests/self_proof_results.py) | Local | Add the signed word delta to call depth only. The enclosing invocation must enforce bounds. |
| `vm.alloc_bytes` | [results](../tests/self_proof_results.py) | Local | Append a tag 3 value containing the bytes and return its index with the new arena. |
| `vm.alloc_i64` | [results](../tests/self_proof_results.py) | Local | Append a tag 2 integer and return its index with the new arena. |
| `vm.alloc_list` | [results](../tests/self_proof_results.py) | Local | Append a tag 7 list of value IDs and return its index with the new arena. |
| `vm.alloc_map` | [results](../tests/self_proof_results.py) | Local | Append a tag 8 list of pairs and return its index. Sorting and uniqueness are caller obligations. |
| `vm.alloc_str` | [results](../tests/self_proof_results.py) | Local | Append a tag 4 string and return its index with the new arena. |
| `vm.alloc_sum` | [results](../tests/self_proof_results.py) | Local | Append a tag 6 alternative with one payload ID and return its index with the new arena. |
| `vm.alloc_val` | [results](../tests/self_proof_results.py) | Local | Return the old length and arena extended by exactly the supplied record. |
| `vm.arena_init` | [constants](../tests/self_proof_constants.py) | Local | Initialize only unit, false and true at indices 0, 1 and 2 with empty unused fields. |
| `vm.checked_add` | [dispatch](../tests/self_proof_dispatch.py) | Local | Return the signed sum or the specified overflow diagnostic exactly when it overflows. |
| `vm.checked_div` | [dispatch](../tests/self_proof_dispatch.py) | Local | Reject zero divisor and minimum divided by −1. Otherwise return the signed quotient truncated toward zero. |
| `vm.checked_mod` | [dispatch](../tests/self_proof_dispatch.py) | Local | Reject zero divisor and minimum modulo −1. Otherwise return signed remainder. |
| `vm.checked_mul` | [conversions](../tests/self_proof_conversions.py) | Local | Return the signed product exactly in range. Reject overflow, including minimum times −1. |
| `vm.checked_neg` | [results](../tests/self_proof_results.py) | Local | Reject the minimum signed operand and return its arithmetic opposite in every other case. |
| `vm.checked_sub` | [dispatch](../tests/self_proof_dispatch.py) | Local | Return the signed difference or the specified overflow diagnostic exactly when it overflows. |
| `vm.eval_region` | [region](../tests/self_proof_region.py) | Open | Match projected instruction transitions and finite observations under shared operations and calls. This does not establish total concrete execution. |
| `vm.fs_change` | [filesystem](../tests/self_proof_filesystem.py) | Composed | Return the updated file map, success bit or error for writes, renames and removals. No external filesystem permission follows. |
| `vm.fs_path_ok` | [dispatch](../tests/self_proof_dispatch.py) | Local | Accept a nonempty UTF-8 path whose first byte is not @. This predicate by itself grants no authority. |
| `vm.fs_without` | [filesystem](../tests/self_proof_filesystem.py) | Composed | Fold the remaining names except the excluded key over the accumulator. Requires a recursive solution and representable key list. |
| `vm.i64_to_str` | [conversions](../tests/self_proof_conversions.py) | Local | Render signed decimal including the exact minimum i64 text. |
| `vm.invoke_fn` | [invoke](../tests/self_proof_invoke.py) | Open | Enforce depth, fuel, precondition, measure, body and postcondition sequencing. Returned state and nested effects still depend on region evaluation. |
| `vm.map_del_vid` | [maps](../tests/self_proof_maps.py) | Composed | Remove all entries whose keys compare equal under the supplied comparator. |
| `vm.map_get_vid` | [maps](../tests/self_proof_maps.py) | Composed | Return the first matching value ID, or no value when the key is absent. |
| `vm.map_put_vid` | [maps](../tests/self_proof_maps.py) | Composed | Insert before the first greater key, replace the first equal key or append. Map laws require ordered inputs and a lawful comparator. |
| `vm.opt_i64_u` | [results](../tests/self_proof_results.py) | Local | Return the selected optional integer or none when out of range. |
| `vm.primary_alias` | [traversals](../tests/self_proof_traversals.py) | Composed | Pick the first matching alias in key order or the hexadecimal ID as fallback. |
| `vm.read_op` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Select the value ID by operand tag, extending the arena for integer literals. Missing registers can default to unit. |
| `vm.read_ops` | [traversals](../tests/self_proof_traversals.py) | Composed | Preserve operand order while threading the updated arena through each read. |
| `vm.run_tests` | [compare](../tests/self_proof_compare.py) | Open | Select tests by name and ID and accumulate outcomes. The error case records zero counters and does not account for failed work. |
| `vm.set_arena` | [results](../tests/self_proof_results.py) | Local | Replace the arena only. Preserve the other ten state fields. |
| `vm.set_opt_i64_u` | [results](../tests/self_proof_results.py) | Local | Update the optional integer at a valid index. Preserve the entire list on failure. |
| `vm.tick` | [dispatch](../tests/self_proof_dispatch.py) | Open | Increment one wrapping counter and compare it with the selected cap. Progress requires a reachable nonoverflow invariant. |
| `vm.val_cmp` | [compare](../tests/self_proof_compare.py) | Open | Recursively compare typed payloads under descending paired rank. Total ordering and equality on valid arenas remain separate obligations. |
| `vm.val_display` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Select the textual primitive rendering by tag or the compound placeholder for other values. |
| `vm.val_u` | [results](../tests/self_proof_results.py) | Local | Return the selected value record or the unit record with empty payloads. |

### wire

| Function | Equation source | Disposition | Reviewed result and boundary |
|---|---|---|---|
| `wire.init_type_pool` | [wire_results](../tests/self_proof_wire_results.py) | Composed | Start with primitive types and, when supplied, register the ordered type pool and its positional references. |
| `wire.opcode_table` | [constants](../tests/self_proof_constants.py) | Local | Return the fixed 65-entry opcode and format table including self and component calls. |
| `wire.parse_blob_map_opt` | [formats](../tests/self_proof_formats.py) | Composed | Default absent or null maps to empty. Otherwise traverse keys and decode the associated byte strings. |
| `wire.parse_block` | [wire_results](../tests/self_proof_wire_results.py) | Open | Thread parameter and instruction types through annotations and terminator parsing. Reading the numeric loop field does not ensure a boolean tag. |
| `wire.parse_branch_target` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Require a nonempty array, u32 block number and parsed trailing operands in order. |
| `wire.parse_call_target_str` | [formats](../tests/self_proof_formats.py) | Composed | Distinguish self, explicit alias and explicit digest. Unprefixed 64-byte text falls back to an alias when hex decoding fails. |
| `wire.parse_decl` | [wire_results](../tests/self_proof_wire_results.py) | Open | Thread the signature, regions, mocks and pools in order. Synonymous field pairs still need the driver’s exclusivity checks. |
| `wire.parse_document` | [wire_results](../tests/self_proof_wire_results.py) | Open | Validate version, collect declarations, types and aliases. Extra fields and duplicate-key history require independent rejection. |
| `wire.parse_effects_opt` | [traversals](../tests/self_proof_traversals.py) | Composed | Fold recognized names into the seven-bit effect mask, default missing effects to zero and reject unknown names. |
| `wire.parse_i64_seq_opt` | [traversals](../tests/self_proof_traversals.py) | Composed | Preserve absence or null. Require an ordered array of signed integer cells otherwise. |
| `wire.parse_inst` | [wire_results](../tests/self_proof_wire_results.py) | Composed | Read the destination and opcode, dispatch by format and return the complete instruction and updated pool or first error. |
| `wire.parse_mocks_opt` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Default missing mocks to empty. Decode clock, randomness, file and network fields in order. |
| `wire.parse_operand` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Distinguish scalar values, return and three indexed sigils. Require an unsigned decimal suffix for an index. |
| `wire.parse_operands_from` | [traversals](../tests/self_proof_traversals.py) | Composed | Parse the ordered suffix from the nonnegative start and stop on the first operand error. |
| `wire.parse_opt_operand_field` | [dispatch](../tests/self_proof_dispatch.py) | Composed | Preserve absence or JSON null. Otherwise parse exactly the selected field. |
| `wire.parse_opt_region` | [wire_results](../tests/self_proof_wire_results.py) | Composed | Preserve absence or parse ordered blocks while threading pool and index updates. |
| `wire.parse_terminator` | [formats](../tests/self_proof_formats.py) | Open | Decode return, jump, branch, match and trap payloads. A trap with extra fields needs a separate arity check. |
| `wire.parse_type` | [type_parser](../tests/self_proof_type_parser.py) | Composed | Start the unique guarded type traversal at arena length with an empty path. The native postcondition alone proves delegation. |
| `wire.parse_type_list` | [wire_results](../tests/self_proof_wire_results.py) | Composed | Parse type indices left to right with the previous pool and table, preserving first failure. |
| `wire.parse_type_walk` | [type_parser](../tests/self_proof_type_parser.py) | Composed | Reject exhausted paths and cycles and use the unique decreasing child recurrence. Requires shared arena reads, counts and interning. |
| `wire.parse_u32_json` | [results](../tests/self_proof_results.py) | Local | Accept an integer cell in 0 through 4294967295. Reject invalid tags, absent cells and out-of-range values. |
