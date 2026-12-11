"""Always-lightweight loopback broker for a single lazy-loaded GPU Bonsai process."""
from __future__ import annotations
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import base64
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import secrets
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import common as C
from common import ServiceError
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import ai_telemetry

MAX_BODY=1_200_000
MODEL_ROUTES={"/v1/chat/completions","/v1/completions","/completion","/tokenize"}
MODELS={"object":"list","data":[{"id":C.ALIAS,"object":"model","owned_by":"local"}]}
DEFAULT={"mode":"adaptive","seconds":300,"minutes_max":15,"gaps":[],"loads":[]}
MARKER=C.MARKER

class Busy(ServiceError):pass

def idle_for(cfg):
    base=cfg["seconds"]
    ceiling=cfg["minutes_max"]*60
    if cfg["mode"]=="fixed" or len(cfg["gaps"])<6:
        return min(base,ceiling)
    # Cover the most common recent return intervals; leave a warm-up-sized margin.
    # Very long gaps stay useful as evidence that keeping memory indefinitely isn't worthwhile.
    gaps=sorted(cfg["gaps"][-32:])
    warm=sorted(cfg["loads"][-12:] or [12])[len(cfg["loads"][-12:] or [12])//2]
    durations=[90,120,180,240,300,420,600,750,900,1200,1500,1800]
    target=max(90,min(ceiling,int(gaps[math.ceil(.65*len(gaps))-1]+max(10,min(warm*2,90)))))
    return min(ceiling,min(durations,key=lambda seconds:abs(seconds-target)))

class Manager:
    def __init__(self,auth,settings=None):
        self.auth=auth
        self.settings_file=settings or C.HOME/"idle-settings.json"
        self.cfg={**DEFAULT,"gaps":[],"loads":[]}
        self.condition=threading.Condition()
        self.proc=None
        self.web=None
        self.adopted_web=None
        self.stop_adopted=False
        self.opencode="stopped"
        self.port=None
        self.child_auth=None
        self.owned=None
        self.active=0
        self.starting=False
        self.paused=False
        self.epoch=0
        self.last_end=None
        self.last_observed_success=None
        self.last_error=None
        self.closing=False
        self.done=threading.Event()
        self.read_settings()

    def read_settings(self):
        if not self.settings_file.is_file(): return
        try:
            w=json.loads(self.settings_file.read_text(encoding="utf-8"))
            if w["mode"] not in ("adaptive","fixed") or type(w["seconds"]) is not int or not 60<=w["seconds"]<=1800 or type(w["minutes_max"]) is not int or not 2<=w["minutes_max"]<=30:
                return
            self.cfg.update(mode=w["mode"],seconds=w["seconds"],minutes_max=w["minutes_max"],
                gaps=[x for x in w["gaps"] if type(x) is int and 0<=x<=1800][-32:],
                loads=[x for x in w["loads"] if type(x) is int and 0<x<=150][-12:])
        except (ValueError,KeyError,OSError,TypeError): pass

    def save_settings(self):
        t=self.settings_file.with_suffix(".tmp")
        try:
            t.write_text(json.dumps(self.cfg),encoding="utf-8")
            os.replace(t,self.settings_file)
        except OSError:
            self.last_error="Could not save timing preferences."

    def settings(self,d):
        if not isinstance(d,dict) or set(d)!={"mode","seconds","minutes_max","expected_broker_pid"}:
            raise ServiceError("Invalid idle configuration.")
        if d["mode"] not in ("adaptive","fixed") or type(d["seconds"]) is not int or not 60<=d["seconds"]<=1800 or type(d["minutes_max"]) is not int or not 2<=d["minutes_max"]<=30:
            raise ServiceError("Choose 60–1800 seconds and an idle cap of 2–30 minutes.")
        with self.condition:
            expected_pid=d["expected_broker_pid"]
            if type(expected_pid) is not int or expected_pid!=os.getpid() or self.closing:
                raise Busy("The local broker changed or stopped. Check the idle settings and try again.")
            self.cfg.update(mode=d["mode"],seconds=d["seconds"],minutes_max=d["minutes_max"])
            self.save_settings()
            return self.status()

    def status(self):
        with self.condition:
            if self.web is not None and self.web.poll() is not None:
                self.web=None
                self.opencode="error"
            if self.adopted_web is not None and C.listener_identity(C.WEB)!=self.adopted_web:
                self.adopted_web=None
                self.opencode="stopped"
            self.detect_exit()
            owner="managed" if self.proc else "none"
            state="starting" if self.starting else "loaded" if self.proc else "unloaded"
            available,total=C.memory()
            return {"service":MARKER,"api":1,"broker_pid":os.getpid(),"model":C.ALIAS,"model_state":state,"owner":owner,
                    "active":self.active,"paused":self.paused,"idle_seconds":idle_for(self.cfg),
                    "idle_mode":self.cfg["mode"],"requested_seconds":self.cfg["seconds"],"cap_minutes":self.cfg["minutes_max"],
                    "idle_for_seconds":0 if self.last_end is None or self.active else int(time.monotonic()-self.last_end),
                    "learned_gaps":len(self.cfg["gaps"]),"cold_observations":len(self.cfg["loads"]),
                    "opencode":self.opencode,"message":self.last_error,
                    "available_gib":round(available/(1<<30),1)}

    def detect_exit(self):
        if self.proc is not None and self.proc.poll() is not None:
            C.end_model_process(self.proc)
            self.proc=None
            self.port=None
            self.child_auth=None
            C.release_residency(self.owned)
            self.owned=None
            self.last_error="The managed Bonsai process exited."
            C.lifecycle("model-child-exited")

    def find_or_start(self):
        # Do not borrow unauthenticated listeners, even if they look like Bonsai.
        if C.listen(C.GPU_COMPAT) or C.listen(C.CPU_PORT):
            raise Busy("A compatibility or CPU model port is occupied; that process was left alone.")
        lock=C.acquire_residency()
        proc=None
        try:
            if any(C.listen(p) for p in (18080,18081,18083,C.GPU_COMPAT,C.CPU_PORT,C.CHILD)):
                raise Busy("Another model service took its port before startup.")
            avail,total=C.memory()
            if avail < 9*(1<<30):
                raise Busy(f"Only {avail/(1<<30):.1f} GiB RAM available; close memory-heavy apps for a cold load.")
            if not (C.EXE.is_file() and C.WEIGHTS.is_file() and C.ONEAPI.is_file()):
                raise ServiceError("A required Bonsai, model, or oneAPI installation is missing.")
            start=time.monotonic()
            child_auth=secrets.token_urlsafe(36)
            proc=C.model_process(child_auth)
            until=start+95
            while time.monotonic()<until and proc.poll() is None:
                try:
                    code,data=C.local_request(C.CHILD,"/health",timeout=2)
                    if code==200 and data["status"]=="ok":
                        if not C.verified_model_owner(C.CHILD,proc.pid):
                            raise ServiceError("The managed local model listener could not be verified.")
                        code,_=C.local_request(C.CHILD,"/v1/models",timeout=4)
                        if code not in (401,403):
                            raise ServiceError("The isolated model child did not enforce its local credential.")
                        code,models=C.local_request(C.CHILD,"/v1/models",key=child_auth,timeout=4)
                        if code!=200 or [i["id"] for i in models.get("data",[])]!=[C.ALIAS]:
                            raise ServiceError("Unexpected model on the managed process port.")
                        return C.CHILD,proc,lock,max(1,round(time.monotonic()-start)),child_auth
                except (OSError,ValueError,KeyError,http.client.HTTPException):pass
                time.sleep(.45)
            raise ServiceError("Bonsai did not complete its cold load.")
        except BaseException:
            try: C.end_model_process(proc)
            finally:C.release_residency(lock)
            raise

    @contextmanager
    def lease(self,observation=False):
        with self.condition:
            until=time.monotonic()+107
            while self.starting and not self.closing:
                remaining=until-time.monotonic()
                if remaining<=0: raise Busy("Bonsai is still starting. Try again shortly.")
                self.condition.wait(remaining)
            if self.closing or self.paused:
                raise Busy("The model service is paused or stopping.")
            self.detect_exit()
            prior=self.last_observed_success if observation else None
            gap=None if prior is None else min(1800,round(time.monotonic()-prior))
            if self.port is None:
                self.starting=True
            start=self.starting
            self.active+=1
        try:
            if start:
                try:
                    port,proc,owned,seconds,child_auth=self.find_or_start()
                    with self.condition:
                        self.port,self.proc,self.owned,self.child_auth=port,proc,owned,child_auth
                        self.last_error=None
                        if seconds is not None:
                            self.cfg["loads"]=(self.cfg["loads"]+[seconds])[-12:]
                            self.save_settings()
                except Busy as e:
                    with self.condition:self.last_error=str(e)
                    raise
                except Exception as e:
                    with self.condition:self.last_error=str(e) if isinstance(e,ServiceError) else "A local start check failed."
                    raise
                finally:
                    with self.condition:
                        self.starting=False
                        self.condition.notify_all()
            with self.condition:
                port,child_auth=self.port,self.child_auth
            if port is None or child_auth is None:
                raise ServiceError("The isolated model child is unavailable.")
            completed=[False]
            yield port,child_auth,completed
            if observation and completed[0]:
                with self.condition:
                    if gap is not None and self.last_observed_success==prior:
                        self.cfg["gaps"]=(self.cfg["gaps"]+[gap])[-32:]
                        self.save_settings()
                    self.last_observed_success=time.monotonic()
        finally:
            with self.condition:
                self.active-=1
                if self.active==0:self.last_end=time.monotonic()
                self.condition.notify_all()

    def unload(self,*,reason="manual"):
        event={"manual":"model-unloaded-manual","idle":"model-unloaded-idle",
               "shutdown":"model-unloaded-shutdown"}[reason]
        with self.condition:
            if self.active or self.starting:raise Busy("Bonsai is handling a live request; retry after it finishes.")
            self.detect_exit()
            had_model=self.proc is not None
            if had_model:
                C.end_model_process(self.proc)
                self.proc=None
                C.release_residency(self.owned)
                self.owned=None
            self.port=None
            self.child_auth=None
            if had_model:
                C.lifecycle(event)

    def monitor(self):
        while not self.done.wait(1):
            with self.condition:
                self.detect_exit()
                if self.proc and not self.active and self.last_end is not None and time.monotonic()-self.last_end>=idle_for(self.cfg):
                    try:self.unload(reason="idle")
                    except OSError:self.last_error="Could not unload the managed model."

    def start_web(self):
        with self.condition:
            if self.closing:raise Busy("The broker is stopping.")
            if self.web is not None and self.web.poll() is None:return
            if self.adopted_web is not None and C.listener_identity(C.WEB)==self.adopted_web:return
            if C.listen(C.WEB):
                previous=verified_managed_web(self.auth)
                if previous is None:
                    raise Busy("The OpenCode control port is occupied by an unverified process; it was left alone.")
                self.adopted_web=previous
                self.opencode="running"
                self.last_error=None
                C.lifecycle("opencode-reconnected",opencode_pid=previous[0])
                return
            if not C.OPENCODE.is_file():raise ServiceError("The pinned OpenCode binary is missing.")
            env=C.web_environment(self.auth)
            env["OPENCODE_PASSWORD"]=web_password(self.auth)
            self.web=C.start_process([str(C.OPENCODE),"serve","--hostname",C.HOST,"--port",str(C.WEB)],env=env)
            self.opencode="starting"
            proc=self.web
        begin=time.monotonic()
        while time.monotonic()-begin<14 and proc.poll() is None:
            if C.listen(C.WEB) and verified_managed_web(self.auth,expected_pid=proc.pid) is not None:
                with self.condition:
                    if self.web is not proc: break
                    self.opencode="running"
                    self.last_error=None
                    C.lifecycle("opencode-ready",opencode_pid=proc.pid)
                    return
            time.sleep(.2)
        with self.condition:
            if self.web is proc:
                C.end_process(proc)
                self.web=None
                self.opencode="error"
                self.last_error="The managed OpenCode server did not become ready."
        raise ServiceError("The managed OpenCode server did not become ready.")

    def stop_web(self,allow_adopt=True):
        with self.condition:
            if self.active or self.starting:raise Busy("A model request is live; wait before stopping OpenCode.")
            C.end_process(self.web)
            if allow_adopt and self.adopted_web is not None:
                old=self.adopted_web
                if verified_managed_web(self.auth)!=old:
                    raise ServiceError("The previous OpenCode process could not be verified; it was left alone.")
                cmd=[str(C.SYS/"taskkill.exe"),"/PID",str(old[0]),"/F"]
                p=subprocess.run(cmd,capture_output=True,timeout=5,creationflags=C.FLAGS)
                if p.returncode and C.listener_identity(C.WEB)==old:
                    raise ServiceError("The verified OpenCode process did not stop.")
                C.lifecycle("opencode-previous-stopped",opencode_pid=old[0])
                self.adopted_web=None
            self.web=None
            self.opencode="stopped"

    def shutdown(self,stop_adopted=False):
        with self.condition:
            if self.active or self.starting:raise Busy("A model request is live; wait before stopping the stack.")
            self.closing=True
            self.paused=True
            self.stop_adopted=stop_adopted

    def close(self):
        with self.condition:
            self.done.set()
            self.closing=True
            # Only the HTTP shutdown endpoint triggers normal service exit; it checks active.
            self.stop_web(self.stop_adopted)
            self.unload(reason="shutdown")

def web_password(auth):
    return hmac.new(auth.encode(),b"local-opencode-web",hashlib.sha256).hexdigest()

def verified_managed_web(auth,expected_pid=None):
    """Recognize only our previous authenticated, loopback-only OpenCode server."""
    identity=C.listener_identity(C.WEB)
    if not identity or (expected_pid is not None and identity[0]!=expected_pid):return None
    script=(f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={identity[0]}';"
            "if(!$p){exit 4}; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
            "$p | Select ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    try:
        p=subprocess.run([str(C.PS),"-NoProfile","-NonInteractive","-Command",script],capture_output=True,
                         creationflags=C.FLAGS,timeout=7)
        if p.returncode:return None
        meta=json.loads(p.stdout)
        if Path(str(meta.get("ExecutablePath")))!=C.OPENCODE or not re.search(
                rf"\bserve\s+--hostname\s+127\.0\.0\.1\s+--port\s+{C.WEB}\b",
                str(meta.get("CommandLine",""))):return None
        conn=http.client.HTTPConnection(C.HOST,C.WEB,timeout=3)
        try:
            conn.request("GET","/api/info")
            if conn.getresponse().status not in (401,403):return None
        finally:conn.close()
        credential="Basic "+base64.b64encode(("opencode:"+web_password(auth)).encode()).decode()
        conn=http.client.HTTPConnection(C.HOST,C.WEB,timeout=4)
        try:
            conn.request("GET","/api/info",headers={"Authorization":credential})
            response=conn.getresponse()
            result=json.loads(response.read(32769))
            # OpenCode's own local API answers with a JSON object only for authenticated clients.
            if response.status!=200 or not isinstance(result,dict):return None
        finally:conn.close()
        return identity if C.listener_identity(C.WEB)==identity else None
    except (OSError,ValueError,subprocess.SubprocessError,http.client.HTTPException):
        return None

class Handler(BaseHTTPRequestHandler):
    # Unknown route, status chatter, and prompt bodies are never logged.
    def log_message(self,*_):pass
    def setup(self):
        super().setup()
        self.connection.settimeout(12)
    def write_json(self,code,data):
        body=json.dumps(data,ensure_ascii=True).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)
    def gate(self):
        expect=f"{C.HOST}:{self.server.server_port}"
        supplied=self.headers.get("Authorization","")
        allowed=False
        if self.headers.get("Host")==expect and self.headers.get("Origin") is None and supplied.isascii():
            master=self.server.manager.auth
            allowed=hmac.compare_digest(supplied,"Bearer "+master)
            inference=(self.command=="GET" and self.path=="/v1/models") or (self.command=="POST" and self.path in MODEL_ROUTES)
            if not allowed and inference:
                allowed=hmac.compare_digest(supplied,"Bearer "+C.provider_token(master))
        if not allowed:
            self.write_json(403,{"error":"Private loopback service"})
            return False
        return True
    def do_GET(self):
        try:
            if not self.gate():return
            if self.path=="/v1/models":self.write_json(200,MODELS)
            elif self.path=="/health":self.write_json(200,{"status":"ok","service":MARKER})
            elif self.path=="/_local/status":self.write_json(200,self.server.manager.status())
            else:self.write_json(404,{"error":"Unknown endpoint"})
        except (OSError,ValueError,http.client.HTTPException):pass
    def do_POST(self):
        try:
            if not self.gate():return
            try:n=int(self.headers.get("Content-Length","-1"))
            except ValueError:n=-1
            if not 0<n<=MAX_BODY or self.headers.get("Transfer-Encoding"):
                return self.write_json(400,{"error":"A bounded JSON request is required"})
            data=self.rfile.read(n)
            try:value=json.loads(data)
            except (ValueError,UnicodeError):
                return self.write_json(400,{"error":"Invalid JSON"})
            if not isinstance(value,dict):
                return self.write_json(400,{"error":"Expected a JSON object"})
            mgr=self.server.manager
            if self.path in MODEL_ROUTES:
                if "model" in value and value["model"]!=C.ALIAS:
                    return self.write_json(400,{"error":"Unknown local model"})
                if value.get("n",1)!=1:
                    return self.write_json(400,{"error":"Only one generation per request is supported"})
                return self.forward(data,value.get("stream") is True)
            if self.path=="/_local/settings": return self.write_json(200,mgr.settings(value))
            if self.path=="/_local/model/unload":mgr.unload()
            elif self.path=="/_local/opencode/start":mgr.start_web()
            elif self.path=="/_local/opencode/stop":mgr.stop_web()
            elif self.path in ("/_local/stop","/_local/stop-broker"):
                mgr.shutdown(self.path=="/_local/stop")
                try:
                    C.lifecycle("requested-stack-stop" if self.path=="/_local/stop" else "requested-broker-stop")
                    self.write_json(200,{"stopping":True})
                finally:
                    # The accepted stop must not depend on acknowledgement delivery.
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            else:return self.write_json(404,{"error":"Unknown endpoint"})
            self.write_json(200,mgr.status())
        except Busy as e:
            self.write_json(409,{"error":str(e)})
        except ServiceError as e:
            self.write_json(503,{"error":str(e)})
        except (BrokenPipeError, ConnectionResetError, socket.timeout):pass
        except (OSError,ValueError,http.client.HTTPException,subprocess.SubprocessError):
            self.write_json(503,{"error":"The local service could not complete this request."})

    def forward(self,data,want_stream):
        mgr=self.server.manager
        measured=self.path!="/tokenize"
        reading=ai_telemetry.observe("broker",C.ALIAS,phase="loading") if measured else nullcontext()
        with reading as observed, mgr.lease(observation=measured) as (port,child_auth,completed):
            if observed is not None:
                observed.phase("ingest",engine_pid=getattr(mgr.proc,"pid",None))
                if want_stream:
                    # This local engine emits its own timed counters; no estimated speeds.
                    request=json.loads(data)
                    request["timings_per_token"]=True
                    data=json.dumps(request,ensure_ascii=True).encode("ascii")
            metrics=ai_telemetry.StreamMetrics(observed) if observed is not None and want_stream else None
            c=http.client.HTTPConnection(C.HOST,port,timeout=190 if want_stream else 95)
            sent=False
            try:
                c.request("POST",self.path,data,{"Content-Type":"application/json","Connection":"close","Authorization":"Bearer "+child_auth})
                res=c.getresponse()
                ctype=res.getheader("Content-Type","application/json")
                streaming=want_stream and ctype.lower().startswith("text/event-stream")
                # http.client already removes upstream HTTP chunk framing; never copy it.
                if not streaming:
                    body=res.read(2_000_001)
                    if len(body)>2_000_000:raise ServiceError("The local inference response exceeded its limit.")
                self.send_response(res.status)
                self.send_header("Content-Type",ctype)
                self.send_header("Cache-Control","no-store")
                self.send_header("Connection","close")
                if not streaming:self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                sent=True
                self.close_connection=True
                self.connection.settimeout(25)
                if streaming:
                    while True:
                        chunk=res.read1(8192)
                        if not chunk:break
                        self.wfile.write(chunk);self.wfile.flush()
                        if metrics is not None and 200<=res.status<300:
                            metrics.feed(chunk)
                else:
                    self.wfile.write(body);self.wfile.flush()
                completed[0]=200<=res.status<300
                if observed is not None and completed[0]:
                    if streaming:
                        if metrics is not None and (metrics.done or metrics.final) and not metrics.failed:
                            observed.finish()
                    else:
                        outcome=ai_telemetry.decode_metrics(body)
                        if outcome:
                            observed.record(outcome)
                            observed.finish()
            except (OSError,http.client.HTTPException):
                if not sent:self.write_json(503,{"error":"No valid reply arrived from the local model within its request window."})
            finally:c.close()

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False

def main():
    m=Manager(C.token())
    with Server((C.HOST,C.PORT),Handler) as server:
        server.manager=m
        threading.Thread(target=m.monitor,daemon=True).start()
        C.lifecycle("broker-listening",port=C.PORT)
        try:
            server.serve_forever(poll_interval=.2)
        except BaseException:
            C.lifecycle("broker-loop-exception")
            raise
        finally:
            try:m.close()
            finally:C.lifecycle("broker-loop-ended")

if __name__=="__main__":main()
