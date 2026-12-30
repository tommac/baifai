# Report where earlier output went

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| An earlier build must never look current | Separate runs passed but the combined arithmetic session failed on ac10654. After the successful build the next refusal moved x.bf to x.bf.old. The expected transcript omitted that notice. Adding the notice made the full three-command session pass. | Give the agent a structured output disposition on refusal. After success followed by refusal require the previous bytes only at the archived path, no current artifact and no newly granted proof. A second refusal must leave the archive unchanged. A write error must never report a successful move. | Existing text notice now required in the session. Structured disposition proposed, unsigned. No changes to contracts, builds, limits or signed population. |

The original failed transcript and corrected file contained 22,554 and
22,567 visible o200k_base tokens. Provider totals are unavailable.
