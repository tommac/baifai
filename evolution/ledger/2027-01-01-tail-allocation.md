Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Carry the store through recursive input conversion | A freshly initialized export can lose its counter guarantee if any nested argument or constructor replaces the store. | Add BAIFAI frame conditions for recursive sums, tuples and loop accumulators. Require an explicit list of fields a successful call may change. Reject a changed signed clock, wrong recursive argument, lost accumulator or stale constructor. | Open. The [allocation test](../../tests/tail_allocation.py) checks the pinned guest externally. The guest has no corresponding frame rule. |

The test checked all seven JSON conversion graphs, seven constructors
and the slot allocator in the inspected 8d8e857feb6d VM. It followed 149
blocks, 29 syntactic success paths and four loop back edges. Each successful
store comes from the input or a checked call on an already tracked store.
The allocator copies fields 1 through 9 unchanged. The argument applies
by induction on successful finite evaluations of the typed, pure SSA.
The test does not establish termination, JSON semantics, argument values,
arena layout or memory availability. This remains an unsigned proposal.

The first negative-control draft targeted the map helper and result tag
instead of the two map result tuples. The corrected test rejected 14
mutations for their intended reasons. The two harness snapshots used
2429 visible o200k_base tokens each. Provider totals are unavailable.
