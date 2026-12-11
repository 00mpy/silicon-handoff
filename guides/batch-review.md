# Review a codebase in saved batches

This Windows tool gives a first-pass local review of a frozen Git commit. It does not edit or execute the selected code or use any cloud model. Each packet records the exact paths and line ranges sent to Bonsai; generated benchmark/activity data and marked omissions are recorded separately. A finding still needs source verification and a regression test before applying a fix.

Start the managed local AI service from the Control panel. In PowerShell, run this from the Silicon Handoff checkout. Adjust the output and installed runtime paths without putting review files in a public or synced checkout.

~~~powershell
$repo = (Get-Location).Path
$out = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\reviews\release-check'
$jobs = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\runtime\ReviewBridge\jobs-v2'
python .\scripts\review_local_batches.py --repo $repo --ref HEAD --out $out --plan
python .\scripts\review_local_batches.py --repo $repo --ref HEAD --out $out --jobs-root $jobs
~~~

The public runtime uses its fixed Bonsai model. An existing Apex-compatible runtime can be supplied by pointing **--jobs-root** at its trusted installed jobs-v2 directory. The old **--apex-jobs** spelling remains an alias. Do not point either option at code supplied by a project being reviewed. The runner only uses the installed service's authenticated loopback connection and will not grant tools or contact a provider.

In another PowerShell window opened in the same checkout, set the same output path and follow the durable status file:

~~~powershell
$out = Join-Path $env:LOCALAPPDATA 'SiliconHandoff\reviews\release-check'
python .\scripts\review_local_batches.py --out $out --watch
~~~

The watch command is read-only and Ctrl+C stops only the display. It distinguishes waiting for the local service, waiting for another job, local inference, retrying and saved progress. Times are the latest recorded updates, not proof that a worker is still alive. The first command prepares **coverage-plan.json** without loading a model. A live run appends finished batches to **batches.jsonl** and keeps **progress.json** current.

- Rerun the same live command with exactly the same Git ref, output folder, model and packet options to resume. Use a new folder after changing the immutable source plan; use a full commit ID instead of a moving branch name if you intend to resume.
- **--limit 10** saves up to ten additional batches. If the service is paused, busy or has another model loaded, the runner waits without interrupting it; the default wait is five minutes. Change **--wait-seconds** if helpful. For a deliberate pause, create an empty file named **pause** in the output folder; remove it before resuming.
- A bounded reply is retried if incomplete. Review packets are not credited until the answer's complete JSON and in-packet line references have been validated. On **retry_needed**, the worker exits with code 2; check the reason before resuming. Never edit the receipts or copy unrelated ones into the folder.
- Keep output private. It contains project file names, line numbers and model-generated findings, not a public release report.

Publishing the benchmark website is separate from review. The [site maintenance guide](site-maintenance.md) covers rebuilding and validating benchmark pages without rerunning hardware measurements.
