"""Fail-closed public checkout scan. Emits only path labels and rule IDs, never matched values."""
import argparse
import getpass
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ALLOW_ROOT = {".gitattributes", ".gitignore", "README.md", "LICENSE", "THIRD_PARTY.md", "SECURITY.md", "dependencies.json", "Install-FromGitHub.ps1"}
ALLOW_TREE = {"docs","guides","package","scripts","model-check",".github","tests"}
ALLOW_SUFFIX = {"",".md",".txt",".cjs",".js",".html",".css",".svg",".cmd",".ps1",".py",".cs",".csproj",".config",".json",".yml",".yaml",".toml"}
BLOCK_NAMES = re.compile(r"(?i)(?:^|[._-])(?:id_rsa|id_ed25519|broker-token|passwd|secret|credentials|projects|config\.local)(?:[._-]|$)")
BLOCK_DIRS = {".git",".venv","venv","runtime","results","downloads","profile","node_modules","__pycache__","logs","cache"}
PATTERNS = [
    ("private-key",re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("access-token",re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{30,}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|xox[baprs]-[A-Za-z0-9-]{12,}|AKIA[A-Z0-9]{16})\b")),
    ("credential-assignment",re.compile(r"""(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token)\b["']?\s*[:=]\s*["'][A-Za-z0-9+/_=.-]{20,}["']""")),
    ("private-address",re.compile(r"(?i)\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})(?::\d{2,5})?(?=[/\s'\"<]|$)")),
    ("personal-path",re.compile(r"(?i)(?:[A-Z]:[\\/](?:users[\\/]|local-ai(?:[\\/]|$)|users?data[\\/])|/(?:home|users)/[A-Za-z0-9_-]+/|OneDrive\s+-\s+[A-Za-z0-9])")),
    ("network-share",re.compile(r"(?i)(?:^|[\s'\"])(?:\\\\|//)[A-Za-z0-9_-]+[\\/][A-Za-z0-9_-]+[\\/]")),
    ("url-credentials",re.compile(r"https?://[^/\s:@]+:[^/\s@]+@")),
]
EMAIL = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.I)
BIO = re.compile(r"(?mi)^(?:owner|author|copyright|created by|developer|maintainer)\s*[:=-]\s*[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\s*$")
MAX=2_000_000

def allowed_email(value):
    domain=value.rsplit("@",1)[1].lower()
    return domain in {"example.com","example.org","example.invalid","users.noreply.github.com"}

def scan_path(name):
    parts=PurePosixPath(name).parts
    if not parts or name.startswith("/") or any(p in (".","..") for p in parts):
        return "invalid-path"
    # The optional native front end is source only. Keep every admitted file
    # under the same size, mode, name and content checks as the rest of the repo.
    native_panel = len(parts)==3 and parts[:2]==("ui","ControlPanel")
    if (len(parts)==1 and name not in ALLOW_ROOT) or (
            len(parts)>1 and parts[0] not in ALLOW_TREE and not native_panel):
        return "outside-public-layout"
    if any(p.lower() in BLOCK_DIRS for p in parts) or BLOCK_NAMES.search(parts[-1]):
        return "runtime-or-private-name"
    suffix = PurePosixPath(name).suffix.lower()
    native_markup = native_panel and (suffix==".xaml" or parts[-1]=="app.manifest")
    if suffix not in ALLOW_SUFFIX and not native_markup:
        return "unexpected-file-type"
    return None

def scan(data, forbidden=()):
    if b"\0" in data: return [(1,"binary-or-non-utf8")]
    try: s=data.decode("utf-8-sig")
    except UnicodeError: return [(1,"binary-or-non-utf8")]
    flags=[]
    for n,line in enumerate(s.splitlines(),1):
        for label,pattern in PATTERNS:
            if pattern.search(line): flags.append((n,label))
        if BIO.search(line): flags.append((n,"personal-credit"))
        if any(not allowed_email(m.group()) for m in EMAIL.finditer(line)): flags.append((n,"personal-email"))
        if any(word in line.casefold() for word in forbidden): flags.append((n,"operator-forbidden-literal"))
    return sorted(set(flags))

def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--scope",choices=("Index","History","Both"),default="Both")
    a=p.parse_args(argv)
    root=a.repo.resolve()
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_TERMINAL_PROMPT="0",GIT_NO_REPLACE_OBJECTS="1")
    def git(*args):
        return subprocess.run(["git","--no-pager","-c","core.fsmonitor=false","-C",str(root),*args],
                              env=env,capture_output=True,check=True,timeout=35).stdout
    person=set(x.strip().casefold() for x in os.environ.get("SILICON_HANDOFF_FORBIDDEN","").split(";") if len(x.strip())>=4)
    user=getpass.getuser().strip().casefold()
    if len(user)>=6 and user not in {"runneradmin","administrator","system","runner","containeradministrator"}:
        person.add(user)
    seen=set()
    count=0
    failed=False
    def emit(location, rule, line=1):
        nonlocal failed
        failed=True
        if any(x in location.casefold() for x in person) or any(px.search(location) for _,px in PATTERNS):
            location="[redacted path]"
        print(f"{location}:{line}: {rule}")
    def check(name,mode,oid,where):
        nonlocal count
        if (name,oid) in seen: return
        seen.add((name,oid))
        count+=1
        if count>3000: raise RuntimeError("Scan exceeds the public audit scope; split the release.")
        loc=f"{where}/{name}"
        issue=scan_path(name)
        if issue: emit(loc,issue); return
        if mode not in {"100644","100755"}: emit(loc,"link-or-gitlink"); return
        size=int(git("cat-file","-s",oid))
        if not 0<=size<=MAX: emit(loc,"oversized"); return
        for line,rule in scan(git("cat-file","blob",oid),person): emit(loc,rule,line)
    if a.scope in {"Index","Both"}:
        for item in git("ls-files","--stage","-z").split(b"\0"):
            if not item: continue
            info,name=item.split(b"\t",1); mode,oid,stage=info.decode("ascii").split()
            if stage!="0": emit("index","unresolved-index"); continue
            check(name.decode("utf-8"),mode,oid,"index")
    if a.scope in {"History","Both"}:
        commits=git("rev-list","--all","--max-count=201").decode("ascii").splitlines()
        if len(commits)>200: raise RuntimeError("History exceeds the release audit cap (200 commits).")
        for sha in commits:
            data=git("show","-s","--format=%ae%n%ce%n%an%n%cn%n%B",sha).decode("utf-8")
            lines=data.splitlines()
            for index,address in enumerate(lines[:2]):
                github_committer=(index==1 and address==("noreply@" "github.com") and lines[3]=="GitHub")
                if not (github_committer or allowed_email(address)): emit(sha[:8],"nonpublic-commit-email")
            for n,line in enumerate(data.splitlines()[2:],3):
                for _,rule in scan(line.encode(),person): emit(sha[:8],rule,n)
            for item in git("ls-tree","-rz","--full-tree",sha).split(b"\0"):
                if not item: continue
                info,name=item.split(b"\t",1); mode,_typ,oid=info.decode("ascii").split()
                check(name.decode("utf-8"),mode,oid,sha[:8])
    if count==0: emit("audit","no-public-files")
    print(f"Audit {'FAILED' if failed else 'passed'}: {count} unique path/blob pairs scanned.")
    return 1 if failed else 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print(f"Audit could not complete ({type(exc).__name__}). Nothing is cleared for publication.",file=sys.stderr)
        raise SystemExit(2)
