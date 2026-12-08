# Security and privacy

Run this on a trusted, single-user Windows workstation. This is neither a multi-tenant security product nor an operating-system sandbox. Do not expose its loopback ports through a tunnel, proxy, firewall exception, browser extension, container mapping or port forward.

- Install the pinned public artifacts from their upstreams. The installer and optional dependency tools may make network requests during setup. The packaged review uses an isolated OpenCode profile, a loopback provider, denied tools and disabled integrations. This is a local inference configuration, not a certified air-gap. The interactive OpenCode terminal can ask permission to edit or run commands; only grant access you intended.
- Only register trusted local worktrees. The bridge scopes by Git and filters common credentials and large/generated files, but cannot prove arbitrary source contains no secrets. Never submit untrusted repos, secrets, customer data you're not allowed to process or special projects that must not be read. Local reports, suggested patches and staged source can contain sensitive content. Do not publish them by default.
- The broker's credential and generated profile belong in local application state, not in Git. The Windows bridge and panel verify the installed broker process before using the management credential. OpenCode gets a separate inference credential rather than settings or shutdown access. Stop the old local services before updating. Raw local results remain on disk. A host invoking the job can receive limited metadata; an interactive caller must consciously opt into reading raw results.
- Do not run an unfamiliar patch or accept findings without inspection. The static project site has no service endpoints. It cannot send a job to your local computer.
- Never post credentials, private logs or a private diff publicly. If reporting a problem, start with the version, hardware class and a minimal synthetic example.

If a secret has been committed or published, treat it as exposed and revoke or rotate it rather than merely removing it from the latest commit.
