"""Command-line and Windows control panel for the private service manager."""
from __future__ import annotations
import base64
import http.client
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import common as C
from common import ServiceError
from service import web_password

def status():
    try:
        code,x=C.local_request(C.PORT,"/_local/status",key=C.token())
    except OSError:
        return None
    if code!=200 or x.get("service")!=C.MARKER or x.get("api")!=1:
        raise ServiceError("The local port owner could not be verified. No service was changed.")
    return x

def require(command,body=None,timeout=25):
    code,res=C.local_request(C.PORT,command,{},C.token(),timeout) if body is None else C.local_request(C.PORT,command,body,C.token(),timeout)
    if code!=200:raise ServiceError(res.get("error","The local service rejected the operation."))
    return res

def start_broker():
    existing=status()
    if existing:return existing
    if C.listen(C.PORT):
        raise ServiceError("A different program occupies the local control port.")
    C.token()
    try:
        p=C.start_broker_process()
    except OSError as exc:
        C.lifecycle("broker-launch-error")
        raise ServiceError("Could not launch the background service.") from exc
    until=time.monotonic()+8
    while time.monotonic()<until:
        current=status()
        if current:return current
        if p.poll() is not None:break
        time.sleep(.15)
    raise ServiceError("The local broker did not start. No model was loaded.")

def stop_all():
    if not status():return {"service":"stopped"}
    require("/_local/stop")
    until=time.monotonic()+12
    while time.monotonic()<until:
        if not C.listen(C.PORT):return {"service":"stopped"}
        time.sleep(.3)
    raise ServiceError("The services are still winding down. Check again shortly.")

def start_all():
    start_broker()
    return require("/_local/opencode/start")

def open_terminal():
    start_all()
    k=C.token()
    env=C.web_environment(k)
    env["OPENCODE_PASSWORD"]=web_password(k)
    cwd=C.HOME/"workspace"
    cwd.mkdir(parents=True,exist_ok=True)
    subprocess.Popen([str(C.OPENCODE),"--server",f"http://{C.HOST}:{C.WEB}"],cwd=cwd,env=env,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    return status()

def bind_caption_icon(root, path):
    """Set the installed ICO on Tk's native frame, not just the Tk default."""
    if os.name != "nt" or not path.is_file():
        return lambda: None
    import ctypes
    from ctypes import wintypes as w

    user32 = ctypes.windll.user32

    def api(name, result, *args):
        function = getattr(user32, name)
        function.restype, function.argtypes = result, args
        return function

    ancestor = api("GetAncestor", w.HWND, w.HWND, w.UINT)
    metrics = api("GetSystemMetrics", ctypes.c_int, ctypes.c_int)
    load_icon = api("LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR,
                    w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
    message = api("SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    destroy = api("DestroyIcon", w.BOOL, w.HANDLE)
    is_window = api("IsWindow", w.BOOL, w.HWND)
    dpi_for_window = getattr(user32, "GetDpiForWindow", None)
    metrics_at_dpi = getattr(user32, "GetSystemMetricsForDpi", None)
    if dpi_for_window is not None and metrics_at_dpi is not None:
        dpi_for_window = api("GetDpiForWindow", w.UINT, w.HWND)
        metrics_at_dpi = api("GetSystemMetricsForDpi", ctypes.c_int, ctypes.c_int, w.UINT)

    icons, frames = {}, {}

    def apply(event):
        if event.widget is not root:
            return
        frame = ancestor(root.winfo_id(), 2)  # GA_ROOT: Tk's decorated HWND
        if not frame:
            return
        dpi = dpi_for_window(frame) if dpi_for_window and metrics_at_dpi else 0
        for kind, width_metric, height_metric in ((0, 49, 50), (1, 11, 12)):
            width = metrics_at_dpi(width_metric, dpi) if dpi else metrics(width_metric)
            height = metrics_at_dpi(height_metric, dpi) if dpi else metrics(height_metric)
            size = (width, height)
            if size not in icons:
                icons[size] = load_icon(None, str(path), 1, width, height, 0x10)
            handle = icons[size]
            if handle and message(frame, 0x007F, kind, 0) != handle:
                previous = message(frame, 0x0080, kind, handle)  # WM_SETICON
                frames.setdefault((frame, kind), previous)

    root.bind("<Map>", apply, add="+")

    def release():
        for (frame, kind), previous in frames.items():
            if is_window(frame) and message(frame, 0x007F, kind, 0) in icons.values():
                message(frame, 0x0080, kind, previous)
        for handle in set(icons.values()) - {None, 0}:
            destroy(handle)

    return release


def ui(start_on_open=False):
    import tkinter as tk
    from tkinter import ttk, font as tkfont
    from panel_theme import PanelTheme, MODES, PREFERENCE_NAME

    root=tk.Tk();root.title("Silicon Handoff Control");root.minsize(640,435)
    release_icon = bind_caption_icon(root, Path(__file__).with_name("silicon-handoff.ico"))
    def report_theme_error(text):
        theme_notice.configure(text=text)
        theme_notice.pack(anchor="w")
    theme=PanelTheme(root,C.HOME/PREFERENCE_NAME,report_theme_error)
    standard=tkfont.Font(root=root,family="Segoe UI",size=10)
    heading=tkfont.Font(root=root,family="Segoe UI",size=22,weight="bold")
    root.option_add("*Font",standard.name)
    frame=ttk.Frame(root,padding=20);frame.pack(fill="both",expand=True)
    header=ttk.Frame(frame);header.pack(fill="x")
    ttk.Label(header,text="Local AI Control",font=heading).pack(side="left",anchor="w")
    choices=ttk.Frame(header);choices.pack(side="right",anchor="e")
    ttk.Label(choices,text="Theme:").pack(side="left",padx=(0,6))
    def select_theme():
        theme_notice.pack_forget()
        theme.select()
    for option in MODES:
        ttk.Radiobutton(choices,text=option,variable=theme.choice,value=option,
                        command=select_theme).pack(side="left",padx=(0,6))
    ttk.Label(frame,text="OpenCode and Bonsai on this PC only. Nothing is exposed to the network.").pack(anchor="w",pady=(0,14))
    status_text=tk.StringVar(value="Checking local services…")
    ttk.Label(frame,textvariable=status_text,justify="left",wraplength=585).pack(anchor="w")
    buttons=ttk.Frame(frame);buttons.pack(fill="x",pady=12)
    events=queue.Queue();activity=None;pending=None;controls=[];tuning=[]
    message=tk.StringVar(value="")
    mode=tk.BooleanVar(value=True);seconds=tk.StringVar(value="300");cap=tk.StringVar(value="15")
    settings_owner=None;settings_ready=False
    def update_controls(blocked=False):
        for b in controls:b.state(["disabled" if blocked else "!disabled"])
        for field in tuning:field.state(["disabled" if blocked or not settings_ready else "!disabled"])
    def work(fn,notice,passive=False,expected_owner=None):
        nonlocal activity,pending
        # Let one explicit action wait for an in-flight status check, never for
        # another action. Keep the controls disabled until that intent finishes.
        if activity is not None and (passive or activity=="action" or pending is not None):
            return
        if not passive:
            message.set(notice)
            update_controls(True)
        if activity is not None:
            pending=(fn,notice,expected_owner)
            return
        activity="status" if passive else "action"
        def task():
            try:events.put((fn(),None,passive))
            except Exception as e:
                events.put((None,str(e) if isinstance(e,ServiceError) else "The local operation failed.",passive))
        threading.Thread(target=task,daemon=True).start()
    def setinfo(item):
        nonlocal settings_owner,settings_ready
        if not item or item.get("service")=="stopped":
            settings_ready=False
            if item:settings_owner=None
            status_text.set("Services: stopped\nModel: unloaded\nStart services to make OpenCode available. Bonsai loads on its first request.")
            return
        if settings_owner!=item["broker_pid"]:
            mode.set(item["idle_mode"]=="adaptive")
            seconds.set(str(item["requested_seconds"]));cap.set(str(item["cap_minutes"]))
            settings_owner=item["broker_pid"]
        settings_ready=True
        m={"unloaded":"Unloaded (ready to start on the first request)","starting":"Loading Bonsai…","loaded":"Loaded on Arc GPU"}[item["model_state"]]
        status_text.set(f"Services: running  •  OpenCode: {item['opencode']}\n"
                        f"Model: {m}  •  Active requests: {item['active']}\n"
                        f"Idle: {item['idle_for_seconds']}s / {item['idle_seconds']}s  •  "
                        f"{item['idle_mode'].capitalize()}  •  {item['learned_gaps']} timing samples\n"
                        f"Available memory: {item['available_gib']} GiB")
    def listen():
        nonlocal activity,pending,settings_ready
        try:
            item,error,passive=events.get_nowait()
        except queue.Empty:pass
        else:
            activity=None
            if pending is not None:
                (fn,notice,expected_owner),pending=pending,None
                if expected_owner is not None and (error or not item or item.get("broker_pid")!=expected_owner):
                    if error:settings_ready=False
                    else:setinfo(item)
                    message.set("Idle settings were not saved. Check the local services and try again.")
                    update_controls()
                else:
                    work(fn,notice,expected_owner=expected_owner)
            else:
                if error:
                    if passive:settings_ready=False
                    message.set(error)
                else:
                    setinfo(item)
                    if not passive:message.set(item.get("message") or "Done." if item else "Done.")
                update_controls()
        root.after(100,listen)
    def periodic():
        work(status,"",True)
        root.after(1700,periodic)
    def b(panel,label,fn,notice):
        btn=ttk.Button(panel,text=label,command=lambda:work(fn,notice))
        btn.pack(side="left",padx=(0,5));controls.append(btn);return btn
    b(buttons,"Start services",start_all,"Starting the broker and OpenCode; model still unloaded…")
    b(buttons,"Stop services",stop_all,"Stopping managed services only…")
    b(buttons,"Restart services",lambda:(stop_all(),start_all())[1],"Restarting managed services only…")
    b(buttons,"Open OpenCode",open_terminal,"Opening the local OpenCode terminal…")
    btns=ttk.Frame(frame);btns.pack(fill="x")
    b(btns,"Release model memory",lambda:require("/_local/model/unload"),"Releasing managed model memory…")
    tune=ttk.LabelFrame(frame,text="Idle memory settings",padding=10);tune.pack(fill="x",pady=15)
    adapt=ttk.Checkbutton(tune,text="Adapt to recent use",variable=mode)
    adapt.grid(row=0,column=0,columnspan=2,sticky="w")
    ttk.Label(tune,text="Default / fixed idle seconds").grid(row=1,column=0,sticky="w",pady=4)
    idle=ttk.Spinbox(tune,from_=60,to=1800,textvariable=seconds,width=8)
    idle.grid(row=1,column=1,sticky="w",padx=(10,0))
    ttk.Label(tune,text="Maximum minutes").grid(row=2,column=0,sticky="w")
    maximum=ttk.Spinbox(tune,from_=2,to=30,textvariable=cap,width=8)
    maximum.grid(row=2,column=1,sticky="w",padx=(10,0))
    def save():
        if not settings_ready or settings_owner is None:return
        try:d={"mode":"adaptive" if mode.get() else "fixed","seconds":int(seconds.get()),
               "minutes_max":int(cap.get()),"expected_broker_pid":settings_owner}
        except ValueError:
            message.set("Enter whole numbers for the idle settings.");return
        work(lambda:require("/_local/settings",d),"Saving local settings…",expected_owner=settings_owner)
    x=ttk.Button(tune,text="Save",command=save);x.grid(row=2,column=2,padx=15)
    tuning.extend((adapt,idle,maximum,x));update_controls()
    ttk.Label(frame,textvariable=message,wraplength=585,style="PanelNote.TLabel").pack(anchor="w")
    theme_notice=ttk.Label(frame,style="PanelNote.TLabel",wraplength=585)
    def initial():
        if start_on_open:
            work(start_all,"Starting the background services. Bonsai stays unloaded.")
        periodic()
    root.after(20,listen);root.after(20,initial)
    try:
        root.mainloop()
    finally:
        release_icon()

def main():
    cmd=sys.argv[1] if len(sys.argv)>1 else "ui"
    actions={"start-broker":start_broker,"start":start_all,"stop":stop_all,"restart":lambda:(stop_all(),start_all())[1],
             "unload":lambda:require("/_local/model/unload"),"status":lambda:status() or {"service":"stopped"},
             "open":open_terminal,"terminal":open_terminal,"stop-opencode":lambda:require("/_local/opencode/stop")}
    if cmd in ("ui","ui-start"):return ui(start_on_open=cmd=="ui-start")
    if cmd=="check-opencode":
        try:
            start_all()
            key="Basic "+base64.b64encode(("opencode:"+web_password(C.token())).encode()).decode()
            client=http.client.HTTPConnection(C.HOST,C.WEB,timeout=5)
            client.request("GET","/api/info",headers={"Authorization":key})
            response=client.getresponse()
            data=response.read(30001)
            client.close()
            if response.status!=200 or not isinstance(json.loads(data),dict):
                raise ServiceError("OpenCode's local authenticated status check did not succeed.")
            print(json.dumps({"open_code":"verified","port":C.WEB,"cloud_pairing":"disabled"}))
        except (ServiceError,OSError,ValueError,http.client.HTTPException):
            print(json.dumps({"error":"OpenCode's local authenticated status check did not succeed."}))
            raise SystemExit(1)
        return
    if cmd not in actions:
        print("Commands: "+", ".join(["ui",*actions]))
        return
    try:
        print(json.dumps(actions[cmd](),ensure_ascii=True))
    except (ServiceError,OSError,http.client.HTTPException,subprocess.SubprocessError) as e:
        print(json.dumps({"error":str(e) if isinstance(e,ServiceError) else "The local operation failed."},ensure_ascii=True))
        raise SystemExit(1)

if __name__=="__main__": main()
