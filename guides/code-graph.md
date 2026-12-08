# Interactive source map

Open `docs/code-graph.html` in a browser, or follow the link from Documentation → Code map and searchable context. Select a file to see its outgoing and incoming connections. Search by file name or area, and use the relationship legend to distinguish imports, script references, site assets and any compiler-resolved calls.

The map describes a static snapshot, not a running service trace. It excludes private files, PDFs, model weights, histories and raw source excerpts. Some references are computed at runtime and are not visible to these checks. A file with no connections shown can still be important.

## What the local bridge did

For a pre-release run, the registered source was a private local copy of the staged candidate. Both requests used the bridge defaults, with no requested chip or engine override. The graph job chose CPU and indexed 1,224 symbols; this snapshot had no compiler-resolved C# call edges. A separate search for useful starting files was routed to the Intel NPU and returned eight results. That NPU pass selected entry points, not dependency or call-graph edges. There was no generation on the GPU.

## Regenerate without publishing

1. Use a clean local Git snapshot with only material approved for the map. The bridge uses the default hardware choice when no hardware option is supplied.
2. Run the local bridge's graph action for the snapshot. An optional automatic rank action can find likely starting points; nothing depends on its output.
3. Produce the static map from tracked paths and documented source references. The optional inputs take only the bridge's embedded graph JSON and ranking paths, not generated prose or copied code.

        python scripts/build_code_graph.py --snapshot PRIVATE_SNAPSHOT --bridge-graph BRIDGE_HTML --ranking RANK_JSON --output docs/assets/code-graph-data.js

4. Check the map and run the site validator and publication audit. Do not publish the bridge's private result folder. Deploy the generated docs files only after a release decision.
