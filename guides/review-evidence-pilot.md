# Review evidence selection pilot

This is a local candidate, not a change to any installed bridge or to the published 72-trial benchmark.

## What failed

For the synthetic committed snapshot the regression test placed first in lexical retrieval. Repeated terms in example code crowded out the implementation before the shortlist's 72-window cutoff. The original selected support was 2,441 characters and the actual model prompt was 641 tokens at a 4,096-token engine context. The failure was before prompt assembly, not context truncation. Raising the support budget from 2,700 to 8,100 characters with the same shortlist still did not find the implementation.

## What changed

For read-only Python reviews, the bridge follows a statically resolved call from a selected test window to the definition in the full frozen snapshot. It reserves room for the pair within the same 2,700-character support budget. No test, source module, or model-supplied command is executed by this lookup. Ambiguous and unsupported imports are not chased. Numbered excerpts use the original source line numbers. The warm production prompt limit, NPU routing, knowledge graph defaults, and fix-mode write scope are unchanged.

## Acceptance checks for this pilot

Score the model's explanation, both citations and the response contract independently. Do not use the older exact-string fixture scorer to decide whether the prose is right. Use only synthetic answers for retained inspection. The positive control has a single-known fault; the negative control has the same test with a clean implementation, so citing the evidence alone is insufficient. To pass, the answer must report the correct observed and expected values, distinguish bug versus no bug, and cite the implementation and test lines correctly.

A single warm Bonsai 2.5 27B PTQ1_0 model on Windows Arc used the same 4,096-token context for all six calls. Each route was tested once with the buggy and clean cases:

| Route | Bug | Clean | Prompt tokens, bug / clean |
| --- | --- | --- | --- |
| Direct, both files supplied | Found, with both correct citations | No false finding, both citations correct | 386 / 389 |
| Bridge, CPU ranking and link | Found, with both correct citations | No false finding, both citations correct | 775 / 778 |
| Bridge, verified NPU ranking and graph | Found, with both correct citations | No false finding, both citations correct | 819 / 822 |

This was a single synthetic Python task pair, not evidence of broad review reliability, repository-wide review, or that the entire pipeline is faster. Check larger projects, different code and language patterns, absent evidence, and clean controls before returning to a 72-trial performance matrix. Use an exact frozen historical checkout for comparisons to the original snapshot. Keep raw model answers and local results outside the tracked tree.
