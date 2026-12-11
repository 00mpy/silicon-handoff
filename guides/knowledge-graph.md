# Knowledge graph for code reviews

The normal [code map](code-graph.md) finds source by symbols and references. A project can add decision links to answer a different question: **where is a project decision implemented, and what test exercises it?** It links a small set of decisions written by maintainers to exact locations in source and tests. It is not an automatically generated call graph, a memory store, or a replacement for normal code lookup.

## Try it on Windows

Use an installed runtime that supports the knowledge graph. From the Silicon Handoff checkout, register it under a local project name. If it is already registered, use that name instead.

~~~powershell
.\scripts\Register-Project.ps1 -Id silicon-handoff -Path (Get-Location).Path
$job = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime\ReviewBridge\jobs-v2\Job.cmd'
& $job knowledge --project silicon-handoff --scope head --focus 'listener ownership' --show
~~~

The last command resolves references on the **CPU**. It does not start OpenCode, load Bonsai, need an NPU, or change files in the checkout. Use a local console for `--show`: it displays reference paths and line numbers. A match identifies where to look; open the source and test to check what they actually do.

Read-only reviews check for these references by default, whether you call them from the command line or through local MCP. No extra flag is needed:

~~~powershell
& $job review --project silicon-handoff --scope head --hardware auto --focus 'Check listener ownership and cite the test that covers it.'
~~~

To turn knowledge support off for one review, pass `--knowledge off`, or set `"knowledge": "off"` in the MCP review call. Projects without a usable manifest or matching references still get an ordinary review. This default does not start any additional service, load a model at launch, change `fix` or `rank` jobs, or grant edit permissions. Decision lookup itself is CPU-only.

## Use it directly in managed OpenCode

The Silicon Handoff OpenCode 2.4.6 profile offers the read-only `knowledge_lookup` tool by default when knowledge support is selected in setup. Turning off the setup knowledge default also disables this interactive tool. Open a trusted local Git project in the managed terminal or web session. For example, in the Silicon Handoff repository, ask:

> Use `knowledge_lookup` to find the source and test for listener ownership. Check those references before you answer.

This looks up `guides/knowledge-graph.json` and bounded references from that project's committed `HEAD`. It takes only one short question, not a path or command, and returns repository-relative paths and line numbers. It does not send the manifest, titles or source text to OpenCode, read unstaged changes, fetch Git objects from remotes, edit files, load a model or use the Intel NPU. OpenCode still uses its configured model to respond to the prompt. Missing, stale or unrelated links are a reason to use normal project search.

The new tool does not change approvals for shell, edits or NPU ranking, or add tools to the separate automated review runtime. To disable just the interactive lookup, create an empty marker file in the installed runtime's jobs folder:

~~~powershell
$jobs = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime\ReviewBridge\jobs-v2'
New-Item -Path (Join-Path $jobs 'opencode-knowledge-off') -ItemType File -Force
~~~

Use your actual jobs folder for a custom install. Restart the managed OpenCode services normally when idle so the profile is refreshed. Remove the marker and restart again to restore the lookup. This marker does not affect bridge reviews or your separate, personal OpenCode configuration. For a model-free check of the direct lookup and its profile, run `.\scripts\Test-Install.ps1 -Unit` with this installed runtime.

## When the graph narrows the search

In a knowledge-enabled read-only `head` review using automatic hardware routing, the bridge can narrow the shortlist for optional supporting context and ranking. It first computes the ordinary lexical matches across eligible source. It narrows only when exactly one decision resolves, no relevant decision has stale references, the verified references span at least two files, and the resulting list is smaller. The shortlist combines the verified source and test locations with up to eight matches from the ordinary whole-repository search. That single shortlist can still include relevant material the graph does not know about.

Missing, weak, stale or ambiguous matches keep the ordinary search shortlist. Other scopes and explicit hardware or ranking choices also keep the ordinary candidate list; the review can still include verified excerpts. Neither the full code map nor included diffs are narrowed. Automatic ranking still tries the configured Intel NPU on the smaller, nonempty shortlist. If it cannot run or be verified, the job reports CPU lexical fallback. Bonsai generation still follows the normal automatic GPU route. A smaller shortlist does not by itself prove a faster review. If the answer leaves out a relevant area, rerun with `--knowledge off` for the ordinary, wider search.

## Add a decision to your project

Place the UTF-8 manifest at the exact repository-relative path `guides/knowledge-graph.json`. Use [the example manifest](knowledge-graph.json) as a starting point:

~~~json
{
  "version": 1,
  "decisions": [
    {
      "id": "broker-ownership",
      "title": "Verify broker ownership before authenticated requests",
      "keywords": ["broker identity", "listener ownership"],
      "source": [
        {"path": "package/ReviewBridge/jobs-v2/service-manager/common.py", "anchor": "def broker_connection("}
      ],
      "tests": [
        {"path": "package/ReviewBridge/jobs-v2/service-manager/test_service.py", "anchor": "def test_wrong_process_never_receives_an_authenticated_request("}
      ]
    }
  ]
}
~~~

- Use a unique lowercase, hyphen-separated ID and short, specific keyword phrases of at least two meaningful words. A decision can match a complete normalized keyword phrase in the focus or the exact path of a changed source or test file.
- Use forward-slash paths relative to the Git root. Both arrays are required. Choose a distinctive literal snippet on one line, such as a function definition. Every reference must resolve to exactly one line of eligible source in the same snapshot; a missing, filtered or ambiguous reference makes that whole decision stale. Update the manifest when implementation or tests move.
- The manifest is limited to 16 KiB, 24 decisions, eight keywords per decision and four references in each of the two arrays. At most four distinct reference locations are returned. An absent, invalid or unmatched manifest adds no graph context; the ordinary review is still available. A stale count refers to attempted matches, not a full manifest audit.

## Snapshot and privacy boundaries

The manifest follows the same frozen Git scope as the review. With `head`, only committed HEAD data is used. With `last-commit`, references resolve against HEAD and changes are measured against its parent. With `staged`, references resolve against the index, not unstaged edits. With `working`, the bridge reads working-tree versions of index-tracked files; an untracked manifest or source file is never picked up. Unsafe file types and files that exceed snapshot limits are excluded. A review on an unchanged non-`head` scope may have nothing to review; use `head` for a focused committed-source check.

The manifest is not review evidence. It does not enter the model prompt, code map or diff. A title labels the decision for maintainers; matching uses keywords and paths, then checks the anchors. The model can receive up to 900 characters of linked source and test excerpts within the existing 2,700-character support budget. Diff coverage and review permissions are unchanged by those excerpts. Finding a test reference does not mean the test ran, passed, or proves the finding. Review the code and test yourself and run the appropriate checks separately.

Only register trusted checkouts. Do not put credentials, personal information, client names, private paths, private notes or live job output in a public manifest. Keep all private reports local; they can still contain source excerpts or identifying paths. Knowledge lookup does not upload reports, fetch linked resources, or install another service or package. See [security and privacy](../SECURITY.md) and the [publication audit](release-audit.md).

## What refreshes for each handoff

For each review that reaches packet preparation, the CPU builds the structural code map from the current frozen Git snapshot. With knowledge enabled, it also checks the decision links against that same snapshot. Nothing automatically rewrites the authored decision manifest. Links with stale anchors need a maintainer's edit.

The semantic search results are refreshed for the current question and source candidates. The bridge ranks a bounded shortlist rather than embedding the whole repository: ordinary lookup submits at most 72 candidate source windows; a strong knowledge match can reduce that to at most 12, including the ordinary lexical fallback matches. A successful NPU rank embeds the current question on the NPU even when unchanged source vectors can be reused. New or changed snippet inputs are embedded again. Reuse is limited to the same checkout, exact embedding inputs and matching embedding setup. Cached vectors are eligible for reuse for up to 14 days and may be evicted sooner. The per-user database under `%LOCALAPPDATA%\SiliconHandoff\semantic-cache` is limited to 1,024 vectors and 8 MiB, excluding temporary SQLite journal files. It holds derived vectors and cache keys, not source text or prompts. Keep it private and out of Git. If the cache cannot be used, the NPU still ranks the current candidates without relying on it.

The chosen source and test excerpts are still only evidence. CPU handles Git, exact anchor checks, maps and disk writes; NPU ranks eligible context; Arc generates the review. These are separate jobs, not one Bonsai inference spread across devices.

## Compare with ordinary review

Use the same committed snapshot, focus, warmed Bonsai model, context and reasoning settings in both runs. Use `--hardware auto` in both runs to measure the complete workflow, including how many candidates reach the NPU. To compare graph excerpts without NPU ranking or graph-assisted narrowing, use `--hardware gpu` in both runs instead. Start the managed services in the control panel. Run a short generation before taking measurements, verify the model stays loaded, and avoid other model jobs during the comparison.

~~~powershell
$focus = 'Check listener ownership and cite the test that covers it.'
& $job generate --hardware gpu --tokens 16 --focus 'Reply with ready.'
& $job review --project silicon-handoff --scope head --hardware auto --focus $focus --knowledge off
& $job review --project silicon-handoff --scope head --hardware auto --focus $focus
~~~

Alternate which review goes first and repeat until you have at least three runs per condition. Include a focus unrelated to the manifest and one test in a disposable checkout where a reference is deliberately stale. Check correctness against the actual code and tests before comparing times. Track the evidence locations found, correct source/test citations, omissions and unsupported claims. Record median whole-job time separately from preparation and inference. `phases.knowledge` is lookup time only. Check `knowledge_search_narrowed` and `knowledge_candidates_before`/`knowledge_candidates_after` to see whether search actually narrowed; record the ranking device and generation engine separately. Compare `knowledge_references` (candidate locations) with `knowledge_excerpts` (excerpts included) and `knowledge_context_chars` (their size, not tokens). Record input tokens only if measured consistently with the same tokenizer. Keep cold and warmed model runs separate from cold and warm retrieval. The receipt reports `semantic_candidates`, `semantic_cache_hits`, `semantic_cache_misses` and `semantic_query_on_npu` after successful NPU ranking. A cache hit is not evidence that generation got faster. Compare like cache states and flag CPU fallback runs separately. A successful run, more citations or a faster answer by itself is not evidence of better review quality. See the [baseline testing guide](testing.md).

For a quick, model-free check, run `python scripts/benchmark_knowledge_graph.py --runs 3` from the project root on Windows. It compares evidence selection with a synthetic fixture and mocked generation. Use the warmed comparison above to judge the quality and timing of live answers.

## Design references

The [knowledge-graph (kw) project](https://github.com/ChrisMarxDev/knowledge-graph) is a useful reference for versioned Markdown notes and linked knowledge. At the time of this pilot, its public repository did not list a licence or a native Windows installer, so it was not bundled or installed. The [Open Knowledge Format specification](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md) is a separate Markdown/YAML interchange format. This pilot uses neither project's code nor format, and does not claim compatibility. Its narrow JSON manifest keeps references reviewable in Git without adding a graph database, a Markdown parser or a model requirement to lookup.

Microsoft's [GraphRAG local search](https://microsoft.github.io/graphrag/query/local_search/) is an example of combining graph relationships with source text. This pilot uses the same broad idea, but its links are authored and checked against Git, not extracted by a model. It does not run GraphRAG.
