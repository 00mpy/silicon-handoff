"""Copy only approved local source; index and HEAD are never written."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import review_bridge as old
from knowledge import MANIFEST

SUFFIX=old.EXT|{".xaml",".html",".css"}
EDITABLE={".cs",".fs",".vb",".c",".cpp",".h",".hpp",".rs",".go",".java",".kt",".swift",
          ".js",".jsx",".ts",".tsx",".vue",".svelte",".py",".sql",".html",".css",".xaml"}
MAX_TOTAL=12_000_000
MAX_FILE=240_000
MAX_FILES=800
BADBASE={"nuget.config","appsettings.json","local.settings.json","opencode.json","agents.md",
         "appsettings.development.json",".env"}
SECRET=re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16}|"
                  rb"(?:api[_ -]?key|password|client[_ -]?secret)\s*[=:]\s*['\"][A-Za-z0-9+/_.-]{18,}",re.I)
OID=re.compile(r"^[a-f0-9]{40,64}$")

class JobError(Exception):
    pass

def git(repo,*args):
    return old.git(repo,*args)

def listed(repo,where):
    if where=="index":
        out=git(repo,"ls-files","--stage","-z")
    else:
        if not OID.fullmatch(where):
            raise JobError("Invalid local Git revision.")
        out=git(repo,"ls-tree","-rz","--full-tree",where)
    items={}
    for line in out.split(b"\0"):
        if not line: continue
        desc,raw=line.split(b"\t",1)
        kind,a,b=desc.decode("ascii").split()
        if where=="index" and b!="0":
            raise JobError("Resolve Git merge conflicts before taking a review snapshot.")
        name=raw.decode("utf-8","strict")
        items[name]=(kind,a if where=="index" else b)
    return items

def allowed(name):
    rel=PurePosixPath(name)
    return (len(name)<230 and rel.as_posix()==name and not rel.is_absolute() and
            not any(ord(c)<32 or c in '\\:*?\"<>|' for c in name) and bool(rel.parts) and
            all(not p.startswith(".") and p.casefold() not in old.EXCL and p.rstrip(" .")==p and
                not Path(p).is_reserved() for p in rel.parts) and
            rel.suffix.lower() in SUFFIX and rel.name.lower() not in BADBASE and
            not old.DENY_NAME.search(rel.name))

def live(repo,name):
    p=repo.joinpath(*name.split("/"))
    try:
        for part in (p,*p.parents):
            if part==repo: break
            s=part.lstat()
            if s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return None,True
        before=p.lstat()
        if p.resolve()!=p or not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>MAX_FILE:
            return None,True
        with p.open("rb") as f:
            data=f.read(MAX_FILE+1)
            after=os.fstat(f.fileno())
        if len(data)>MAX_FILE or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
            raise JobError("A tracked file changed while copying; retry once edits are saved.")
        return data,False
    except FileNotFoundError:
        return None,False

def clean(data):
    if len(data)>MAX_FILE or b"\0" in data or SECRET.search(data):
        return None
    try:
        return data.decode("utf-8-sig").replace("\r\n","\n")
    except UnicodeDecodeError:
        return None

def snapshot(repo,scope,dest,*,include_knowledge=False):
    head=git(repo,"rev-parse","HEAD").decode().strip()
    base=git(repo,"rev-parse",head+"^").decode().strip() if scope=="last-commit" else head
    before=listed(repo,base)
    mutable=scope in ("staged","working")
    where="index" if mutable else head
    after=listed(repo,where)
    mapdata={}
    olddata={}
    graph_current=graph_previous=None
    omitted=0
    omitted_changes=0
    size=0
    fingerprint=hashlib.sha256()
    blobs={}
    def blob0(oid):
        if oid not in blobs:
            length=int(git(repo,"cat-file","-s",oid))
            blobs[oid]=clean(git(repo,"cat-file","blob",oid)) if length<=MAX_FILE else None
        return blobs[oid]
    case_seen=set()
    for name in sorted(set(before)|set(after)):
        a,b=before.get(name),after.get(name)
        key=name.casefold()
        if key in case_seen:
            raise JobError("The snapshot has paths that collide on Windows.")
        case_seen.add(key)
        regular=all(obj is None or obj[0] in ("100644","100755") for obj in (a,b))
        if include_knowledge and name==MANIFEST:
            # Same frozen Git scope and file hygiene, but no scratch copy,
            # ordinary source limits, or change evidence for the sidecar.
            if regular:
                if b and scope=="working":
                    data,unsafe=live(repo,name)
                    val=clean(data) if data is not None else None
                    unsafe=unsafe or data is not None and val is None
                elif b:
                    val=blob0(b[1])
                    unsafe=val is None
                else:
                    val,unsafe=None,False
                prev=blob0(a[1]) if a and scope!="head" else None
                if not unsafe and (not a or scope=="head" or prev is not None):
                    graph_current,graph_previous=val,prev
            continue
        if not regular or not allowed(name) or len(mapdata)>=MAX_FILES or size>=MAX_TOTAL:
            omitted+=1
            omitted_changes+=int(a!=b)
            continue
        bad=False
        if b and scope=="working":
            data,bad=live(repo,name)
            val=clean(data) if data is not None else None
            bad=bad or data is not None and val is None
        elif b:
            val=blob0(b[1])
            bad=val is None
        else:
            val=None
        prev=blob0(a[1]) if a and scope!="head" else None
        if bad or (a and scope!="head" and prev is None):
            omitted+=1
            omitted_changes+=1
            continue
        if val is not None:
            data=val.encode()
            if len(data)+size>MAX_TOTAL:
                omitted+=1
                omitted_changes+=int(a!=b or val!=prev)
                continue
            out=dest.joinpath(*name.split("/"))
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_bytes(data)
            mapdata[name]=val
            size+=len(data)
            fingerprint.update(name.encode()+b"\0"+hashlib.sha256(data).digest())
        if prev is not None:
            olddata[name]=prev
    if git(repo,"rev-parse","HEAD").decode().strip()!=head or (mutable and listed(repo,"index")!=after):
        raise JobError("Git changed during snapshot capture. Retry on a stable checkout.")
    files=len(mapdata)
    if graph_current is not None:
        mapdata[MANIFEST]=graph_current
        fingerprint.update(MANIFEST.encode()+b"\0"+hashlib.sha256(graph_current.encode()).digest())
    if graph_previous is not None:
        olddata[MANIFEST]=graph_previous
    if scope=="working":
        # Detect content edits even when the timestamp was preserved.
        for path,val in mapdata.items():
            data,unsafe=live(repo,path)
            if unsafe or data is None or clean(data)!=val:
                raise JobError("Tracked files changed during snapshot capture. Retry when stable.")
    return mapdata,olddata,{"head":head,"base":base,"snapshot":fingerprint.hexdigest(),
                           "files":files,"excluded":omitted,"known_excluded_changes":omitted_changes,
                           "bytes":size}

def diff(a,b,p, n=3):
    aa=(a or "").splitlines(keepends=True)
    bb=(b or "").splitlines(keepends=True)
    def fname(f,data):
        return (f+p) if data is not None else "/dev/null"
    lines=difflib.unified_diff(aa,bb,fname("a/",a),fname("b/",b),n=n)
    return "".join(s if s.endswith("\n") else s+"\n\\ No newline at end of file\n" for s in lines)

def apply_result(answer,mapping,allowed_edits):
    # No shell, patch parser, commands, deletes, or arbitrary file writes from model output.
    candidate=answer.strip()
    fence=chr(96)*3
    blocks=re.findall(fence+r"(?:json)?[ \t]*\r?\n(.*?)\s*"+fence,candidate,re.S|re.I)
    if len(blocks)==1:
        candidate=blocks[0].strip()
    elif len(blocks)>1:
        raise JobError("OpenCode proposed more than one structured patch; no patch was applied.")
    try:
        def unique(pairs):
            d=dict(pairs)
            if len(d)!=len(pairs): raise ValueError("Duplicate JSON member")
            return d
        payload=json.loads(candidate,object_pairs_hook=unique)
    except (ValueError,RecursionError) as e:
        raise JobError("OpenCode did not return a complete structured result; no patch was applied.") from e
    if not isinstance(payload,dict) or set(payload)!={"findings","edits"}:
        raise JobError("The local result format was invalid; no patch was applied.")
    findings=payload["findings"]
    edits=payload["edits"]
    if not isinstance(findings,str) or len(findings)>3500 or not isinstance(edits,list) or len(edits)>8:
        raise JobError("The local result exceeded its bounds; no patch was applied.")
    new={}
    for entry in edits:
        if not isinstance(entry,dict) or set(entry)!={"path","old","new"}:
            raise JobError("An edit did not have the required fields.")
        p,b,a=(entry[k] for k in ("path","old","new"))
        if not all(isinstance(s,str) for s in (p,b,a)) or not b or b==a or max(len(a),len(b))>1800:
            raise JobError("OpenCode returned an invalid replacement.")
        if p not in allowed_edits or p not in mapping or PurePosixPath(p).suffix.lower() not in EDITABLE:
            raise JobError("The proposed patch would leave the authorized source scope.")
        prior=new.get(p,mapping[p])
        if len(list(re.finditer(r"(?="+re.escape(b)+r")",prior)))!=1 or clean(a.encode()) is None:
            raise JobError("A replacement did not match exactly one safe source location.")
        new[p]=prior.replace(b,a,1)
    return findings,new
