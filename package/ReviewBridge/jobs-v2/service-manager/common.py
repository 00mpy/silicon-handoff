"""Shared fixed Windows paths, credentials, and process ownership."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import http.client
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import time
import threading

HERE=Path(__file__).resolve().parent
JOBS=HERE.parent
sys.path.insert(0,str(JOBS))
from residency_gate import Reservation, SlotUnavailable
LOCAL=JOBS.parent.parent
OPEN=LOCAL / "OpenCode"
HOME=Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local")) / "SiliconHandoff"
BIN=LOCAL/"Arc-Engine-Bonsai"/"build-sycl2026"/"bin"
EXE=BIN/"llama-server.exe"
OPENCODE=OPEN/"v2.4.6"/"opencode.exe"
WEIGHTS=LOCAL/"models"/"Ternary-Bonsai-2.5-27B-PTQ1_0.gguf"
PYTHON=Path(sys.executable).with_name("python.exe")
ALIAS="bonsai-2.5-27b"
GPU_COMPAT=18380
CPU_PORT=18381
PORT=18382
CHILD=18383
WEB=18384
MARKER="silicon-handoff"
HOST="127.0.0.1"
WIN=Path(os.environ.get("SystemRoot", r"C:\Windows"))
SYS=WIN/"System32"
PS=SYS/"WindowsPowerShell"/"v1.0"/"powershell.exe"
ONEAPI=HERE/"OneApiEnv.cmd"
FLAGS=getattr(subprocess,"CREATE_NO_WINDOW",0)
DETACH=getattr(subprocess,"DETACHED_PROCESS",0)|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)

class ServiceError(Exception): pass

_AUDIT=threading.Lock()
def lifecycle(event,**numbers):
    """Local diagnostics only: fixed event names, PID/device/return-code integers."""
    try:
        p=HOME/"service-lifecycle.jsonl"
        item={"utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"event":event,"broker_pid":os.getpid()}
        item.update({k:v for k,v in numbers.items() if type(v) is int})
        with _AUDIT:
            if p.is_file() and p.stat().st_size>64000:
                old=HOME/"service-lifecycle.previous.jsonl"
                os.replace(p,old)
            with p.open("a",encoding="utf-8") as f:
                f.write(json.dumps(item,ensure_ascii=True)+"\n")
    except OSError:pass


def token():
    HOME.mkdir(parents=True,exist_ok=True)
    path=HOME/"broker-token.txt"
    try:
        with path.open("x",encoding="ascii") as f:
            f.write(secrets.token_urlsafe(36)+"\n")
    except FileExistsError: pass
    for _ in range(10):
        try:
            value=path.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[A-Za-z0-9_-]{48}",value): return value
        except OSError: pass
        time.sleep(.1)
    raise ServiceError("The local broker token is invalid; do not use this service.")

def listen(port):
    try:
        with socket.create_connection((HOST,port),timeout=.2):return True
    except OSError:return False

def local_request(port,path,value=None,key=None,timeout=3):
    c=broker_connection(timeout) if port==PORT and key is not None else http.client.HTTPConnection(HOST,port,timeout=timeout)
    try:
        h={} if key is None else {"Authorization":"Bearer "+key}
        if value is not None:h["Content-Type"]="application/json"
        c.request("GET" if value is None else "POST",path,
                  None if value is None else json.dumps(value).encode(),h)
        x=c.getresponse(); raw=x.read(256001)
        if len(raw)>256000:raise ServiceError("The local status response was too large.")
        return x.status,json.loads(raw)
    finally:c.close()

_VERIFIED={}

def listener_identity(port):
    # Use the Windows connection owner table: no PowerShell process on the hot request path.
    api=ctypes.windll.iphlpapi.GetExtendedTcpTable
    api.argtypes=[ctypes.c_void_p,ctypes.POINTER(wintypes.DWORD),wintypes.BOOL,wintypes.ULONG,ctypes.c_int,wintypes.ULONG]
    api.restype=wintypes.DWORD
    size=wintypes.DWORD(0)
    api(None,ctypes.byref(size),False,socket.AF_INET,3,0)
    if not 4<=size.value<=4_000_000:return None
    b=ctypes.create_string_buffer(size.value)
    if api(b,ctypes.byref(size),False,socket.AF_INET,3,0)!=0:return None
    n=struct.unpack_from("<I",b)[0]
    if 4+24*n>size.value:return None
    found=[]
    for i in range(n):
        _,ip,p,_,_,pid=struct.unpack_from("<IIIIII",b,4+24*i)
        if socket.ntohs(p&65535)==port:
            found.append((socket.inet_ntoa(struct.pack("<I",ip)),pid))
    if len(found)!=1 or found[0][0]!=HOST:return None
    pid=found[0][1]
    k=ctypes.windll.kernel32
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    k.OpenProcess.restype=wintypes.HANDLE
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    k.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4
    k.GetProcessTimes.restype=wintypes.BOOL
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return None
    try:
        a,b,c,d=[wintypes.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h,ctypes.byref(a),ctypes.byref(b),ctypes.byref(c),ctypes.byref(d)):return None
        return pid,(a.dwHighDateTime<<32)|a.dwLowDateTime
    finally:k.CloseHandle(h)

def _process_argv(raw):
    # Parse Windows quoting with the native parser; never execute any part of the command.
    shell=ctypes.windll.shell32
    parse=shell.CommandLineToArgvW
    parse.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_int)]
    parse.restype=ctypes.POINTER(wintypes.LPWSTR)
    free=ctypes.windll.kernel32.LocalFree
    free.argtypes=[ctypes.c_void_p]
    free.restype=ctypes.c_void_p
    count=ctypes.c_int()
    argv=parse(raw,ctypes.byref(count))
    if not argv:return ()
    try:return tuple(argv[i] for i in range(count.value))
    finally:free(ctypes.cast(argv,ctypes.c_void_p))


def _matches_broker_process(pid):
    script=(f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}';"
            "if(!$p){exit 4}; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
            "$p | Select ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    proc=subprocess.run([str(PS),"-NoProfile","-NonInteractive","-Command",script],
                        capture_output=True,creationflags=FLAGS,timeout=5)
    if proc.returncode or len(proc.stdout)>32768:return False
    data=json.loads(proc.stdout)
    if not isinstance(data,dict) or data.get("ProcessId")!=pid:return False
    exe=data.get("ExecutablePath")
    command=data.get("CommandLine")
    if not isinstance(exe,str) or not exe or not isinstance(command,str) or not command:return False
    dirs={Path(sys.executable).resolve().parent,
          Path(getattr(sys,"_base_executable",sys.executable)).resolve().parent}
    image=Path(exe).resolve()
    if image.parent not in dirs or image.name.lower() not in {"python.exe","pythonw.exe"}:
        return False
    argv=_process_argv(command)
    return (len(argv)==4 and argv[1:3]==("-I","-B") and
            Path(argv[3]).is_absolute() and Path(argv[3]).resolve()==HERE/"service.py")


def broker_connection(timeout):
    """Open an uncredentialed socket and verify the installed broker before any request."""
    identity=listener_identity(PORT)
    if identity is None:
        if listen(PORT):
            raise ServiceError("The local broker listener identity could not be verified.")
        raise ConnectionRefusedError("The local broker is not running.")
    try:
        if _VERIFIED.get(PORT)!=identity:
            if not _matches_broker_process(identity[0]) or listener_identity(PORT)!=identity:
                raise ServiceError("The local broker does not match this installation.")
            _VERIFIED[PORT]=identity
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        raise ServiceError("The local broker listener identity could not be verified.") from exc
    conn=http.client.HTTPConnection(HOST,PORT,timeout=timeout)
    try:
        conn.connect()
        if listener_identity(PORT)!=identity:
            raise ServiceError("The local broker changed before the connection was verified.")
        return conn
    except BaseException:
        conn.close()
        raise


def provider_token(master):
    """A provider credential can only request inference, never administer the broker."""
    return hmac.new(master.encode("ascii"),b"silicon-handoff-inference-v1",hashlib.sha256).hexdigest()


def verified_model_owner(port,expected_pid=None):
    if port!=CHILD:return False
    identity=listener_identity(port)
    if identity is None or (expected_pid is not None and identity[0]!=expected_pid):return False
    if _VERIFIED.get(port)==identity:return True
    script=(f"$l=@(Get-NetTCPConnection -State Listen -LocalPort {port} -ErrorAction SilentlyContinue);"
            "if($l.Count -ne 1 -or $l[0].LocalAddress -ne '127.0.0.1'){ exit 4 };"
            "$p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$l[0].OwningProcess);"
            "if(!$p){exit 4}; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
            "$p | Select ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    p=subprocess.run([str(PS),"-NoProfile","-NonInteractive","-Command",script],
        capture_output=True,creationflags=FLAGS,timeout=8)
    if p.returncode:return False
    d=json.loads(p.stdout)
    if d.get("ProcessId")!=identity[0] or listener_identity(port)!=identity:return False
    cmd=str(d.get("CommandLine",""))
    confirmed=(Path(str(d.get("ExecutablePath",""))) == EXE and str(WEIGHTS).lower() in cmd.lower()
            and bool(re.search(r"(?:-ngl|--n-gpu-layers|--gpu-layers)\s+99\b",cmd)))
    if confirmed:_VERIFIED[port]=identity
    return confirmed

def acquire_residency():
    f=(JOBS/"model-lifecycle.lock").open("a+b")
    try:
        if f.seek(0,2)==0:
            f.write(b".");f.flush()
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        try:
            gate=Reservation()
        except SlotUnavailable as e:
            f.close()  # releasing the legacy byte lock also on a busy benchmark
            raise ServiceError(str(e)) from None
        return f,gate
    except OSError:
        f.close()
        raise ServiceError("Another managed GPU or CPU job owns the large-model slot.")

def release_residency(reservation):
    if reservation is not None:
        stream,gate=reservation
        try:
            stream.close()
        finally:
            gate.close()


def memory():
    class Stat(ctypes.Structure):
        _fields_=[("size",wintypes.DWORD),("load",wintypes.DWORD)]+[(f"n{i}",ctypes.c_ulonglong) for i in range(7)]
    s=Stat();s.size=ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise ServiceError("Available physical memory could not be verified.")
    return s.n1, s.n0

def start_process(args,env=None,cwd=HERE):
    return subprocess.Popen(args,env=env,cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,creationflags=FLAGS)

def start_detached(args, env=None, cwd=HERE):
    """Start a durable Windows background process without borrowing a console."""
    return subprocess.Popen(args, env=env, cwd=cwd,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True,
                            creationflags=DETACH)

def start_broker_process():
    # An ordinary venv python.exe can create a console in its interpreter child
    # even if the launcher was detached. Use the windowless interpreter too.
    pythonw=PYTHON.with_name("pythonw.exe")
    if not pythonw.is_file():
        raise FileNotFoundError("The windowless Python runtime is not installed.")
    return start_detached([str(pythonw), "-I", "-B", str(HERE/"service.py")])

def end_process(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try: proc.wait(6)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(3)

# Windows starts the child in the job before its first thread can run. Do not
# replace this with launch-then-assign, which can leave a model after a crash.
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x2000D
_EXTENDED_STARTUPINFO_PRESENT = 0x80000
_CREATE_UNICODE_ENVIRONMENT = 0x400
_WAIT_OBJECT_0, _WAIT_TIMEOUT, _INFINITE = 0, 258, 0xFFFFFFFF


class _BasicJobLimits(ctypes.Structure):
    _fields_ = [
        ("per_process_user_time", ctypes.c_int64), ("per_job_user_time", ctypes.c_int64),
        ("limit_flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t), ("active_process_limit", wintypes.DWORD),
        ("affinity", ctypes.c_size_t), ("priority_class", wintypes.DWORD),
        ("scheduling_class", wintypes.DWORD),
    ]


class _ExtendedJobLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicJobLimits), ("io_counters", ctypes.c_uint64 * 6),
        ("process_memory_limit", ctypes.c_size_t), ("job_memory_limit", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
    ]


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
        *[(name, wintypes.DWORD) for name in (
            "x", "y", "x_size", "y_size", "x_chars", "y_chars", "fill", "flags")],
        ("show_window", wintypes.WORD), ("reserved_size", wintypes.WORD),
        ("reserved_bytes", wintypes.LPVOID),
        *[(name, wintypes.HANDLE) for name in ("stdin", "stdout", "stderr")],
    ]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("startup", _StartupInfo), ("attributes", wintypes.LPVOID)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE),
                ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]


def _job_kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = wintypes.LPVOID
    size = ctypes.c_size_t
    specs = {
        "CreateJobObjectW": (wintypes.HANDLE, (pointer, wintypes.LPCWSTR)),
        "SetInformationJobObject": (wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, pointer, wintypes.DWORD)),
        "InitializeProcThreadAttributeList": (wintypes.BOOL, (pointer, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(size))),
        "UpdateProcThreadAttribute": (wintypes.BOOL, (pointer, wintypes.DWORD, size, pointer, size, pointer, pointer)),
        "DeleteProcThreadAttributeList": (None, (pointer,)),
        "CreateProcessW": (wintypes.BOOL, (wintypes.LPCWSTR, wintypes.LPWSTR, pointer, pointer,
                            wintypes.BOOL, wintypes.DWORD, pointer, wintypes.LPCWSTR,
                            ctypes.POINTER(_StartupInfoEx), ctypes.POINTER(_ProcessInfo))),
        "TerminateJobObject": (wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)),
        "WaitForSingleObject": (wintypes.DWORD, (wintypes.HANDLE, wintypes.DWORD)),
        "GetExitCodeProcess": (wintypes.BOOL, (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))),
        "CloseHandle": (wintypes.BOOL, (wintypes.HANDLE,)),
    }
    for name, (result, args) in specs.items():
        method = getattr(k, name)
        method.restype, method.argtypes = result, args
    return k


class _JobProcess:
    def __init__(self, kernel, job, process, pid, executable):
        self._kernel, self._job, self._process = kernel, job, process
        self.pid, self._executable = pid, executable
        self.returncode = None

    def wait(self, timeout=None):
        if self.returncode is not None:
            return self.returncode
        ms = _INFINITE if timeout is None else min(max(0, int(timeout * 1000)), _INFINITE - 1)
        status = self._kernel.WaitForSingleObject(self._process, ms)
        if status == _WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(self._executable, timeout)
        code = wintypes.DWORD()
        if status != _WAIT_OBJECT_0 or not self._kernel.GetExitCodeProcess(self._process, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = code.value
        return self.returncode

    def poll(self):
        try:
            return self.wait(0)
        except subprocess.TimeoutExpired:
            return None

    def terminate(self):
        if not self._kernel.TerminateJobObject(self._job, 1):
            raise ctypes.WinError(ctypes.get_last_error())

    kill = terminate

    def close(self):
        # Closing the only non-inheritable job handle also kills descendants.
        for name in ("_job", "_process"):
            handle = getattr(self, name, None)
            if handle:
                self._kernel.CloseHandle(handle)
                setattr(self, name, None)

    def __del__(self):
        self.close()


def start_job_process(args, env=None, cwd=HERE):
    """Create one owned model worker without an unmanaged fallback."""
    k = _job_kernel()
    job = k.CreateJobObjectW(None, None)
    info = _ProcessInfo()
    attrs = None
    initialized = False
    try:
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedJobLimits()
        limits.basic.limit_flags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                         ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())

        size = ctypes.c_size_t()
        k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        if not size.value:
            raise ctypes.WinError(ctypes.get_last_error())
        attrs = ctypes.create_string_buffer(size.value)
        if not k.InitializeProcThreadAttributeList(attrs, 1, 0, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        initialized = True
        handles = (wintypes.HANDLE * 1)(job)
        if not k.UpdateProcThreadAttribute(attrs, 0, _PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                           handles, ctypes.sizeof(handles), None, None):
            raise ctypes.WinError(ctypes.get_last_error())

        si = _StartupInfoEx()
        si.startup.size = ctypes.sizeof(si)
        si.attributes = ctypes.cast(attrs, wintypes.LPVOID)
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
        block = None
        if env is not None:
            entries = (f"{key}={env[key]}" for key in sorted(env, key=str.upper))
            block = ctypes.create_unicode_buffer("\0".join(entries) + "\0\0")
        flags = FLAGS | _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT
        if not k.CreateProcessW(args[0], command, None, None, False, flags,
                                block, str(cwd), ctypes.byref(si), ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        worker = _JobProcess(k, job, info.process, info.pid, args[0])
        job = None
        info.process = None
        return worker
    except OSError as exc:
        raise ServiceError(
            f"Windows could not start the model worker inside its lifetime guard (error {exc.winerror}). "
            "No unmanaged model was started."
        ) from exc
    finally:
        if initialized:
            k.DeleteProcThreadAttributeList(attrs)
        for handle in (job, info.thread, info.process):
            if handle:
                k.CloseHandle(handle)


def end_model_process(proc):
    try:
        end_process(proc)
    finally:
        if isinstance(proc, _JobProcess):
            proc.close()


def model_process(child_auth):
    # Read the oneAPI toolchain environment; do not log or persist process variables.
    out=subprocess.run([str(SYS/"cmd.exe"),"/d","/c","OneApiEnv.cmd"],
        cwd=HERE,capture_output=True,timeout=22,creationflags=FLAGS,check=True)
    env={}
    for line in out.stdout.decode("mbcs","replace").splitlines():
        if "=" in line and not line.startswith("="):
            k,v=line.split("=",1); env[k]=v
    # Install the ephemeral child credential through its environment, not argv or disk.
    env["LLAMA_API_KEY"]=child_auth
    env.pop("LLAMA_API_KEY_FILE",None)
    env["ONEAPI_DEVICE_SELECTOR"]="level_zero:gpu"
    env["GGML_SYCL_ENABLE_VMM"]="0"
    return start_job_process([str(EXE),"--host",HOST,"--port",str(CHILD),"--alias",ALIAS,"--no-webui","-m",str(WEIGHTS),
        "--fit","off","-ngl","99","-c","16384","-np","1","-fa","on","-ctk","f16","-ctv","f16",
        "--jinja","--reasoning-effort","medium","--min-p","0"],env=env,cwd=BIN)

def web_environment(key):
    allowed={"SYSTEMROOT","WINDIR","OS","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS","PROGRAMFILES",
             "PROGRAMFILES(X86)","PROGRAMDATA","COMSPEC","SYSTEMDRIVE","TEMP","TMP","USERPROFILE","USERNAME","LOCALAPPDATA","APPDATA"}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    for var in ("XDG_CONFIG_HOME","XDG_STATE_HOME","XDG_DATA_HOME","XDG_CACHE_HOME"):
        d=HOME/"opencode"/var.lower()
        d.mkdir(parents=True,exist_ok=True)
        env[var]=str(d)
    env.update(PATH=str(SYS)+";"+str(WIN)+r";C:\Program Files\Git\cmd",
               NO_PROXY="127.0.0.1,localhost",HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1",
               OPENCODE_DISABLE_PROJECT_CONFIG="1",OPENCODE_DISABLE_CLAUDE_CODE="1",OPENCODE_DISABLE_AUTOUPDATE="1",
               OPENCODE_DISABLE_MODELS_FETCH="1",OPENCODE_DISABLE_LSP_DOWNLOAD="1",OPENCODE_DISABLE_DEFAULT_PLUGINS="1")
    profile=Path(env["XDG_CONFIG_HOME"])/"opencode"
    profile.mkdir(exist_ok=True)
    # Fixed configuration: Bonsai, optional NPU ranking and read-only project links.
    provider="bonsai/"+ALIAS
    p=[{"action":a,"effect":"deny","resource":"*"} for a in ["provider.use","integration.connect","integration.use",
        "mcp.use","plugin.use","skill.use","websearch.use","experimental.server.pair"]]
    p+=[{"action":a,"effect":"allow","resource":"bonsai"} for a in ["provider.use","integration.use"]]
    p += [{"action":"mcp.use","effect":"allow","resource":"npu"}]
    p += [{"action":"tool.use","effect":"deny","resource":a} for a in
          ["webfetch:*","browser:*","generate_image:*","external_directory:*","shell:git push *"]]
    npu=str(OPEN/"NpuSearch.py")
    cfg={"model":provider,"small_model":provider,"update":"disable","automations":False,"providers":{"bonsai":{
            "name":"Bonsai on demand (this PC)", "package":"@opencode/ai/providers/openai-compatible",
            "settings":{"baseURL":f"http://{HOST}:{PORT}/v1","apiKey":provider_token(key),"timeout":290000},
            "models":{ALIAS:{"name":"Ternary Bonsai 2.5 27B","capabilities":{"tools":True,"input":["text"],"output":["text"]},
                "compatibility":{"reasoningField":"reasoning_content"},"limit":{"context":16384,"output":3072},
                "cost":{"input":0,"output":0}}}}},
         "policies":p,"permissions":[{"action":a,"resource":"*","effect":"ask"} for a in ["shell","edit","npu_rank_code"]],
         "mcp":{"servers":{"npu":{"type":"local","protocol":"legacy","command":[str(PYTHON),"-I",npu],
                               "cwd":".","codemode":False,"timeout":{"execution":25000,"catalog":6000,"startup":6000}}}}}
    lookup=JOBS/"opencode_knowledge.py"
    knowledge_off=any((JOBS/marker).exists() for marker in ("knowledge-default-off","opencode-knowledge-off"))
    if lookup.is_file() and not knowledge_off:
        cfg["policies"].append({"action":"mcp.use","effect":"allow","resource":"knowledge"})
        cfg["permissions"].append({"action":"knowledge_lookup","resource":"*","effect":"allow"})
        cfg["mcp"]["servers"]["knowledge"]={"type":"local","protocol":"legacy",
            "command":[str(PYTHON),"-I","-B",str(lookup)],"cwd":".","codemode":False,
            "timeout":{"execution":10000,"catalog":6000,"startup":6000}}
    path=profile/"opencode.json"
    fd,name=tempfile.mkstemp(prefix="opencode-",suffix=".tmp",dir=profile)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            json.dump(cfg,stream,indent=2)
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)
    return env
