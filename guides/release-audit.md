# Before you publish

Keep the release private until the final candidate passes review and the owner approves publication. Stage only the files you intend to release, then run these checks from the repo in PowerShell 7.2+:

~~~powershell
git status --short --untracked-files=all
git diff --cached --check
git diff --cached --stat
.\scripts\Audit-Public.ps1 -Scope Both
~~~

The audit scans staged files and history reachable from local refs. It flags unexpected file types, links, binaries, oversized files, recognised key formats, embedded credentials, private addresses, personal paths and some author credits. Its output reports filenames and rule IDs, not the matching content. Treat any nonzero result as a release blocker, including a hit on synthetic test data, until the finding has been reviewed and resolved without disabling the scanner or skipping files. Rotate any real secret that was staged or exposed.

Use the process-only `SILICON_HANDOFF_FORBIDDEN` environment variable for additional names, contact details or machine names, separated by semicolons. Never commit the list or put tokens in shell history. Review the staged diff, filenames and file types manually. Confirm there are no unexpected links or generated files. A passing scan does not prove that arbitrary names, encoded data or personal information in an illustration are safe.

Before the first release commit, check `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT` locally. Use approved public display names and an approved GitHub no-reply address. A no-reply address does not hide the display name. If the release policy requires signed commits or tags, verify your signing setup and the resulting signatures before publication. With no commits yet, there is no history to verify. After creating the intended release commit, rerun `-Scope Both` and inspect the exact commit and any tag metadata you plan to push. If anything changes, repeat the checks.

Runtime artifacts, generated credentials, models, registered projects, logs and local results belong outside the public tree. Check upstream attribution and the final Pages artifact, including generated data, images, and files created outside the index. Audit it before public deployment. Static GitHub Pages needs neither private paths nor API keys.
