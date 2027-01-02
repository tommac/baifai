Demand: text-with-holes

# Typed message templates for static responses

## Observation

The documentation MCP invitation uses three escaped text literals across two files. The initialization reply joins an ID and protocol version to raw JSON fragments. A separate tool descriptor and discovery file carry related information. This iteration reconstructed the reply and compared resource IDs to catalog entries in an offline test. A broken quote, mismatched ID or changed descriptor could pass an ordinary string type check.

## Proposal

Let a BAIFAI program declare a typed JSON response with bounded runtime fields and static values shared by a generated discovery file. Check the static values and maximum escaped output size at build time. Permit only exhaustive records and explicit field names. Emit literal spans once. Use the existing runtime encoders for variable fields.

## Acceptance test

Initialize a test server with numeric and string IDs, quotes, backslashes and multibyte characters in values. Parse its responses independently and compare them with the static file. Require the same resource identifier and training download in each. Both compilers must reject a duplicate field, missing required field, unbounded substitution or overflow of the declared response capacity. Compare code size, output bytes and agent-visible tokens with the manual implementation.

## Evidence

The available guest CLI reports BAIFAI 2.2.0 via `--version`. The guide documents records and bounded operations. The offline replay tested the current literal implementation only. This unsigned proposal has no implementation or build result here. No signed population change.
