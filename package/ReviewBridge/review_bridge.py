"""Windows Git registry shared by snapshots. Only register trusted checkouts."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
ID = re.compile(r"^[a-z0-9-]{1,42}$")
EXT = set(".cs .fs .vb .c .cpp .h .hpp .rs .go .java .kt .swift .js .jsx .ts .tsx .vue .svelte .py .rb .php .ps1 .sql .csproj .sln .slnx".split())
EXCL = set("bin obj packages vendor node_modules dist build generated coverage artifacts fixtures snapshots".split())
DENY_NAME = re.compile(r"(secret|credential|private.?key|api.?key|\.generated\.|\.designer\.|\.g\.cs|\.min\.)", re.I)

class UserError(Exception):
    """A sanitized error suitable for the local caller."""

def git(repo, *args):
    exe = shutil.which("git")
    if not exe:
        fallback = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/cmd/git.exe"
        if not fallback.is_file():
            raise UserError("Git for Windows was not found.")
        exe = str(fallback)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1")
    argv = [exe, "--no-pager", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-c",
            "core.hooksPath=NUL", "-C", str(repo)]
    if args and args[0] == "diff":
        raise UserError("Use the bridge snapshot diff, not Git worktree filters.")
    try:
        p = subprocess.run([*argv, *args], env=env, capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UserError("Git could not read the registered worktree.") from exc
    if p.returncode:
        raise UserError("Git could not read that scope; check the repository and required commits.")
    return p.stdout

def projects():
    p = ROOT / "projects.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise UserError("The local project list could not be read.") from exc
    if (not isinstance(data, dict) or len(data) > 32 or
        any(not ID.fullmatch(k) or not isinstance(v, str) or not Path(v).is_absolute() for k,v in data.items())):
        raise UserError("The local project list is invalid.")
    return data

def repo_for(key):
    registry = projects()
    if not isinstance(key, str) or not ID.fullmatch(key) or key not in registry:
        raise UserError("Project is not registered. Use an ID from the local project list.")
    try:
        root = Path(registry[key]).resolve(strict=True)
        worktree = Path(git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    except (OSError, RuntimeError, UnicodeError) as exc:
        raise UserError("The registered repository path is not available.") from exc
    if not root.is_dir() or root != worktree:
        raise UserError("The registered path must be the exact root of a Git worktree.")
    return root
