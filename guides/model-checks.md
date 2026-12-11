# Optional model check with any AI service

Silicon Handoff needs no paid AI service. This separate check gives you a small, repeatable comparison if you already use one and want a second opinion on model behaviour. It works with a subscription chat UI, an API client, or another local model. Nothing in this script contacts a provider, requests an API key, collects telemetry, or changes your local configuration.

The prompt contains **only synthetic inputs** for four checks: exact extraction, arithmetic, a small code-review boundary check, and routing from an explicitly supplied fictional device table. It never includes your repo, logs, settings, account details, or machine identity.

To verify the identity of existing local GGUF files or preview a model choice, use the separate [offline model catalogue](local-model-catalog.md).

## Run it

1. Open PowerShell 7.2+ at the checkout and export the prompt:

   ~~~powershell
   $prompt = Join-Path $env:TEMP 'silicon-handoff-model-prompt.txt'
   .\scripts\Model-Check.ps1 -PromptPath $prompt
   ~~~

   The export refuses to replace an existing file. Omit `-PromptPath` to print the prompt instead.
2. Review the prompt, then paste it into a **fresh conversation** with the selected model, or supply it as a message in your own API client. Turn off web and tools for a comparable run. For an API client, extract the answer text from your provider's response envelope; the script does not need the envelope, credentials, or API metadata. Any usage charges are controlled by the provider and your account.
3. Save the answer as a UTF-8 file, for example `response.json` in your temporary directory. Copy only the JSON object: if the service adds Markdown fences, remove the fences, but don't edit any answers. Track any format problems separately.
4. Validate and score the answer locally:

   ~~~powershell
   .\scripts\Model-Check.ps1 -ResponsePath (Join-Path $env:TEMP 'response.json')
   $LASTEXITCODE
   ~~~

| Exit code | Meaning |
| ---: | --- |
| 0 | Response matched all four reference answers. |
| 1 | Response shape was valid but one or more answers were wrong. |
| 2 | Response could not be read or did not match the required JSON structure. |

## Interpret the results

Run at least three times per model/effort setting, always using the same prompt in a fresh conversation, and keep results and timings locally. Record the service, displayed model, requested effort, and elapsed time separately. A requested or reported setting is **metadata**, not proof of a provider's compute or hardware. A pass does not verify the local bridge, prove model equivalence, or show what chip did the work. For that, use the [local hardware verification](testing.md). The check is a small sanity test, not a benchmark of code quality; don't use it to choose a production configuration without independent local verification.

If you want an external AI to review setup advice, supply a **public documentation link** or fabricate a minimal example and ask it to check prerequisites and list uncertainties. Never paste raw installer logs, local paths, environment variables, repository contents, tokens, or customer data. Apply any suggested settings yourself only after checking them against the local docs and tests.

## Regression test for the checker

From the checkout, run:

~~~powershell
.\model-check\Test-ModelCheck.ps1
~~~

It checks prompt export and overwrite protection, correct and incorrect answers, malformed JSON, duplicate and extra fields, non-string answers and the response size limit. Only temporary synthetic files are created, then removed. This tests the checker itself; no model is called.
