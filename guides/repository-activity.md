# Repository activity and refresh

The activity page is a static GitHub Pages view. A local file links to the hosted dashboard and its public JSON snapshot without showing example activity. The hosted view reads its own validated snapshot and shows the last successful collection time. If it has no snapshot, it says so and links to GitHub itself. The browser does not call the GitHub API or receive a token.

## What the dashboard counts

| Panel | Data source | Boundary |
| --- | --- | --- |
| Dated history | Default-branch commits, public issues and pull requests, published releases and creation dates of visible direct forks | Pull requests are not counted again as issues. A release and its underlying commits are distinct records, not a count of people or work completed. Non-default-branch-only commits, deleted records and data outside collection limits are not promised. |
| Contributors | The paginated GitHub contributors endpoint | Lists public accounts GitHub can attribute. Show unattributed commits only as an aggregate. This is commit attribution, not a complete list of everyone who contributed via reviews, issues or work on other branches. |
| Forks | The paginated list of public direct forks | Show creation and last-push dates from GitHub. Once a fork is gone or private it is not in the current list. GitHub’s network view is better for exploring second-generation forks. |

Use the dashboard for trends and links to the original records, not as a permanent audit log. The [public Events API](https://docs.github.com/en/rest/activity/events) can return no more than 300 events from the past 30 days and can lag. GitHub’s separate [repository activity view](https://docs.github.com/en/rest/repos/repos#list-repository-activities) can complement the dashboard for pushes, merges and branch changes.

## Generate a public snapshot after approval

In a build copy, first create the output directory, then run the public-only collector. Replace the example owner and repository with the actual published repository.

    python scripts/build_repo_activity.py --repo OWNER/REPO --output BUILD_ROOT/assets/repo-activity.json

The command requires the output path explicitly and uses credential-free requests. It confirms the repository is public before collecting. The default reads at most five pages per data source and labels any result capped by pagination. The last valid JSON survives a failed run. For a branch-based Pages deployment, copy the reviewed aggregate to the published docs folder as assets/repo-activity.json before publishing. A deployment that packages a separate build folder can include the same file there instead. Do not commit raw API responses.

## How to keep it current after approval

1. Build the sanitized JSON from public GitHub REST data and run the site validator before uploading the finished site. Deploy only the documentation folder and its snapshot. If GitHub is unavailable or rate-limited, keep the previous successful deployment rather than replacing it with an empty file.
2. Run that build after a public push or fork, plus a modest scheduled sweep (for example, once an hour) for changes such as new issues and PRs. Offer a manual GitHub Actions run. The site shows the last successful snapshot time; **Reload published snapshot** re-reads that file. It does not query GitHub from the visitor’s browser or promise real-time delivery.
3. Keep workflows disabled until release approval. When approved, grant collection read-only access, isolate Pages deploy permissions, and never execute fork or contributor code as part of the refresh. Scheduled runs can be delayed, and GitHub can disable them on inactive public repositories.

Calling GitHub from each browser can work when a small public repo needs only a few requests, but shares a [60-request-per-hour unauthenticated limit](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) per IP. A webhook and separate receiver/storage can record fork events as they happen after setup, but it cannot recover unseen historical events. The inexpensive fit here is a static snapshot plus GitHub’s existing pages for detail.

Primary references: [GitHub Pulse](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/using-pulse-to-view-a-summary-of-repository-activity), [contributors API](https://docs.github.com/en/rest/repos/repos#list-repository-contributors), [forks API](https://docs.github.com/en/rest/repos/forks#list-forks), [network view](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/understanding-connections-between-repositories), [Actions triggers](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows).
