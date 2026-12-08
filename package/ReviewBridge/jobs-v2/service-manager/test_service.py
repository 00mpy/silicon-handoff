"""No-GPU lifecycle tests, exercising actual HTTP, streaming, concurrency and rejection paths."""
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import io
import json
import queue
import subprocess
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import common as C
from service import Busy, Handler, Manager, Server, ServiceError, idle_for, verified_managed_web

class FakeProcess:
    def __init__(self):self.terminated=False
    def poll(self):return 0 if self.terminated else None
    def terminate(self):self.terminated=True
    def wait(self,*_):return 0

class Model(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Authorization") != "Bearer child-test-token":
            self.send_response(401)
            self.send_header("Content-Length","0")
            self.end_headers()
            return
        if self.path=="/completion":
            body=b'{"content":"Canberra"}'
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.end_headers()
            self.wfile.write(body);self.wfile.flush()
            self.server.release.wait(4)
            return
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        self.wfile.write(b"data: first\r\n\r\n");self.wfile.flush()
        self.server.started.set()
        self.server.release.wait(8)
        self.wfile.write(b"data: [DONE]\r\n\r\n")

class BrokerIdentityTests(unittest.TestCase):

    def test_wrong_process_never_receives_an_authenticated_request(self):
        with patch.dict(C._VERIFIED,{},clear=True), \
             patch.object(C,"listener_identity",return_value=(4,11)), \
             patch.object(C,"_matches_broker_process",return_value=False), \
             patch.object(C.http.client,"HTTPConnection") as connect:
            with self.assertRaises(ServiceError):
                C.local_request(C.PORT,"/_local/status",key="synthetic-test-token")
            connect.assert_not_called()

    def test_changed_listener_closes_socket_before_sending_an_http_request(self):
        with patch.dict(C._VERIFIED,{},clear=True), \
             patch.object(C,"listener_identity",side_effect=[(4,11),(4,11),(4,12)]), \
             patch.object(C,"_matches_broker_process",return_value=True), \
             patch.object(C.http.client,"HTTPConnection") as connect:
            with self.assertRaises(ServiceError):
                C.local_request(C.PORT,"/_local/status",key="synthetic-test-token")
            connection=connect.return_value
            connection.connect.assert_called_once()
            connection.close.assert_called_once()
            connection.request.assert_not_called()


class WindowsLifetimeTests(unittest.TestCase):

    def test_background_launcher_survives_its_starter_without_a_console(self):
        # Start and terminate only an isolated synthetic parent. The simulated
        # broker must keep running, must never own a console, and exits itself.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            worker=(
                "import ctypes, pathlib, sys, time\n"
                "root=pathlib.Path(sys.argv[1])\n"
                "window=ctypes.windll.kernel32.GetConsoleWindow()\n"
                "root.joinpath('ready').write_text('console' if window else 'background', encoding='ascii')\n"
                "until=time.monotonic()+12\n"
                "while time.monotonic()<until and not root.joinpath('go').exists(): time.sleep(.05)\n"
                "if root.joinpath('go').exists(): root.joinpath('alive').write_text('yes', encoding='ascii')\n"
            )
            starter=(
                "import sys, time\n"
                "sys.path.insert(0,sys.argv[1])\n"
                "import pathlib, common\n"
                "pythonw=pathlib.Path(sys.executable).with_name('pythonw.exe')\n"
                "common.start_detached([str(pythonw), '-I','-B','-c',sys.argv[3],sys.argv[2]])\n"
                "time.sleep(20)\n"
            )
            import subprocess
            proc=subprocess.Popen([sys.executable,"-I","-B","-c",starter,str(C.HERE),str(root),worker],
                                  stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,creationflags=C.FLAGS)
            try:
                until=time.monotonic()+6
                marker=root/"ready"
                while time.monotonic()<until and not marker.exists() and proc.poll() is None:
                    time.sleep(.05)
                self.assertTrue(marker.exists(),"The background probe never started")
                self.assertEqual(marker.read_text(encoding="ascii"),"background")
                proc.terminate()
                proc.wait(5)
                (root/"go").touch()
                until=time.monotonic()+5
                while time.monotonic()<until and not (root/"alive").is_file():
                    time.sleep(.05)
                self.assertTrue((root/"alive").is_file(),"The worker did not outlive its launcher")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(5)

    def test_only_requested_terminal_uses_a_new_console(self):
        import subprocess
        import control
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(control,"start_all"), patch.object(control,"status"), \
                 patch.object(C,"token",return_value="sample"), \
                 patch.object(C,"web_environment",return_value={}), patch.object(C,"HOME",Path(tmp)), \
                 patch.object(control.subprocess,"Popen") as start:
                control.open_terminal()
                self.assertEqual(start.call_args.kwargs["creationflags"],subprocess.CREATE_NEW_CONSOLE)

    def test_hard_termination_of_holder_stops_only_its_synthetic_child(self):
        # Use the actual Python binary, not a venv trampoline: Popen.kill()
        # must terminate exactly the process holding the only job handle.
        python=sys._base_executable
        script=(
            "import os,sys,time; sys.path.insert(0,sys.argv[1]); import common as c; "
            "p=c.start_job_process([sys.executable,'-I','-B','-c','import time; time.sleep(20)']); "
            "print(os.getpid(),p.pid,flush=True); time.sleep(25)"
        )
        messages=queue.Queue()
        with subprocess.Popen([python,"-I","-B","-c",script,str(C.HERE)],
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                creationflags=C.FLAGS,text=True) as holder:
            def first_line():
                messages.put(holder.stdout.readline().strip())
            threading.Thread(target=first_line,daemon=True).start()
            k=C._job_kernel()
            k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
            k.OpenProcess.restype=wintypes.HANDLE
            child=None
            try:
                row=messages.get(timeout=8)
                self.assertRegex(row,r"^\d+ \d+$",row)
                owner_pid,child_pid=(int(p) for p in row.split())
                self.assertEqual(owner_pid,holder.pid)
                child=k.OpenProcess(0x100000,False,child_pid)  # SYNCHRONIZE only.
                self.assertTrue(child, "The synthetic child was not available to observe.")
                self.assertEqual(k.WaitForSingleObject(child,0),C._WAIT_TIMEOUT)
                holder.kill()
                holder.wait(8)
                self.assertEqual(k.WaitForSingleObject(child,6000),C._WAIT_OBJECT_0)
            finally:
                if holder.poll() is None:
                    holder.kill()
                    holder.wait(8)
                if child:
                    k.CloseHandle(child)


class LifecycleTests(unittest.TestCase):
    def test_failed_stop_ack_still_schedules_shutdown(self):
        for route,stop_full_stack in (("/_local/stop",True),("/_local/stop-broker",False)):
            with self.subTest(route=route):
                handler=Handler.__new__(Handler)
                handler.path=route
                handler.headers={"Content-Length":"2"}
                handler.rfile=io.BytesIO(b"{}")
                handler.gate=Mock(return_value=True)
                handler.server=Mock()
                handler.write_json=Mock(side_effect=BrokenPipeError())
                with patch.object(C,"lifecycle"), patch("service.threading.Thread") as launch:
                    handler.do_POST()
                handler.server.manager.shutdown.assert_called_once_with(stop_full_stack)
                handler.write_json.assert_called_once_with(200,{"stopping":True})
                launch.assert_called_once_with(target=handler.server.shutdown,daemon=True)
                launch.return_value.start.assert_called_once_with()

    def test_manual_shutdown_and_child_exit_have_distinct_events(self):
        # Use a synthetic model and purely local mocks; never contact the broker.
        for reason,expected in (("manual","model-unloaded-manual"),
                                ("shutdown","model-unloaded-shutdown"),
                                ("exit","model-child-exited")):
            with self.subTest(reason=reason), patch.object(Path,"is_file",return_value=False):
                manager=Manager("test")
                manager.proc=FakeProcess()
                manager.port=1
                manager.child_auth="ephemeral"
                with patch.object(C,"lifecycle") as record:
                    if reason=="exit":
                        manager.proc.terminated=True
                        manager.detect_exit()
                        manager.detect_exit()  # Do not repeat the event.
                    elif reason=="shutdown":
                        manager.close()
                    else:
                        manager.unload()
                        manager.unload()  # Nothing to unload; no extra event.
                    record.assert_called_once_with(expected)
                self.assertIsNone(manager.proc)
                self.assertIsNone(manager.port)
                self.assertIsNone(manager.child_auth)


class Tests(unittest.TestCase):
    def setUp(self):
        lifecycle=patch.object(C,"lifecycle")
        self.lifecycle=lifecycle.start()
        self.addCleanup(lifecycle.stop)
        self.root=tempfile.TemporaryDirectory()
        path=Path(self.root.name)/"stats.json"
        self.m=Manager("test-token",path)
        self.proc=FakeProcess()
        self.launches=0
        self.model=ThreadingHTTPServer((C.HOST,0),Model)
        self.model.started=threading.Event()
        self.model.release=threading.Event()
        self.backend=self.model.server_port
        self.m.find_or_start=self.start_model
        self.server=Server((C.HOST,0),Handler)
        self.server.manager=self.m
        self.port=self.server.server_port
        for s in (self.model,self.server):
            threading.Thread(target=s.serve_forever,daemon=True).start()
        self.watch=threading.Thread(target=self.m.monitor,daemon=True)
        self.watch.start()
    def tearDown(self):
        self.model.release.set()
        self.server.shutdown()
        self.model.shutdown()
        self.server.server_close()
        self.model.server_close()
        self.m.done.set()
        self.watch.join(2)
        self.root.cleanup()
    def start_model(self):
        self.launches+=1
        time.sleep(.15)
        return self.backend,self.proc,None,4,"child-test-token"
    def call(self,route,body=None,key="test-token"):
        return C.local_request(self.port,route,body,key,timeout=3)
    def stream(self):
        conn=http.client.HTTPConnection(C.HOST,self.port,timeout=5)
        conn.request("POST","/v1/chat/completions",b'{"stream":true}',
          {"Authorization":"Bearer test-token","Content-Type":"application/json"})
        return conn
    def test_separate_provider_token_cannot_administer_the_broker(self):
        provider=C.provider_token("test-token")
        self.assertNotEqual(provider,"test-token")
        self.assertEqual(self.call("/v1/models",key=provider)[0],200)
        for route,body in (("/_local/status",None),("/_local/settings",{}),
                           ("/_local/opencode/start",{}),("/_local/stop",{})):
            with self.subTest(route=route):
                self.assertEqual(self.call(route,body,key=provider)[0],403)
        self.assertEqual(self.call("/_local/status")[1]["model_state"],"unloaded")

    def test_status_no_load_and_authenticated(self):
        self.assertEqual(self.call("/_local/status",key=None)[0],403)
        self.assertEqual(self.call("/_local/status")[1]["model_state"],"unloaded")
        self.assertEqual(self.call("/v1/models")[1]["data"][0]["id"],C.ALIAS)
        self.assertEqual(self.call("/health")[0],200)
        self.assertEqual(self.launches,0)
    def test_idle_protects_stream_and_releases_afterwards(self):
        conn=self.stream()
        self.assertTrue(self.model.started.wait(4))
        resp=conn.getresponse()
        self.assertEqual(resp.readline(),b"data: first\r\n")
        self.assertEqual(self.call("/_local/status")[1]["active"],1)
        self.assertEqual(self.call("/_local/model/unload",{})[0],409)
        self.assertEqual(self.call("/_local/stop",{})[0],409)
        self.m.last_end=time.monotonic()-10000
        time.sleep(1.1)
        self.assertFalse(self.proc.terminated)
        self.model.release.set()
        self.assertIn(b"[DONE]",resp.read())
        conn.close()
        for _ in range(20):
            if not self.m.active:break
            time.sleep(.05)
        self.m.last_end=time.monotonic()-10000
        for _ in range(24):
            if self.proc.terminated:break
            time.sleep(.08)
        self.assertTrue(self.proc.terminated)
        self.assertEqual(self.call("/_local/status")[1]["model_state"],"unloaded")
        self.assertEqual(self.launches,1)
        self.lifecycle.assert_called_once_with("model-unloaded-idle")
    def test_nonstream_framing_returns_before_upstream_closes(self):
        t=time.monotonic()
        status,body=self.call("/completion",{"prompt":"test","n_predict":4})
        self.assertEqual((status,body),(200,{"content":"Canberra"}))
        self.assertLess(time.monotonic()-t,2)
        self.assertEqual(self.launches,1)
        self.model.release.set()

    def test_learns_bounded_values(self):
        self.assertEqual(idle_for({"mode":"adaptive","seconds":300,"minutes_max":15,"gaps":[],"loads":[]}),300)
        a={"mode":"adaptive","seconds":300,"minutes_max":15,"gaps":[45]*8,"loads":[10]}
        b={**a,"gaps":[900]*8}
        self.assertLess(idle_for(a),300)
        self.assertGreater(idle_for(b),300)
        self.assertLessEqual(idle_for(b),900)
        pid=self.call("/_local/status")[1]["broker_pid"]
        body={"mode":"fixed","seconds":65,"minutes_max":15,"expected_broker_pid":pid}
        self.assertEqual(self.call("/_local/settings",body)[1]["idle_seconds"],65)
        self.assertEqual(self.call("/_local/settings",{**body,"seconds":12})[0],503)
        saved=self.m.settings_file.read_bytes()
        self.assertEqual(self.call("/_local/settings",{**body,"seconds":120,"expected_broker_pid":pid+1})[0],409)
        self.assertEqual(self.m.settings_file.read_bytes(),saved)
        self.assertEqual(self.call("/_local/status")[1]["requested_seconds"],65)
    def test_dns_rebinding_host_and_origin_rejected(self):
        for headers in ({"Host":"unrelated.example.invalid"},{"Origin":"https://other.invalid"}):
            h={"Authorization":"Bearer test-token",**headers}
            c=http.client.HTTPConnection(C.HOST,self.port,timeout=4)
            c.request("GET","/v1/models",headers=h)
            self.assertEqual(c.getresponse().status,403)
            c.close()
    def test_model_child_inference_rejects_missing_credential(self):
        conn=http.client.HTTPConnection(C.HOST,self.backend,timeout=2)
        try:
            conn.request("POST","/completion",b'{}')
            self.assertEqual(conn.getresponse().status,401)
        finally:conn.close()
        self.assertEqual(self.call("/completion",{"prompt":"synthetic"})[0],200)

    def model_start_stubs(self, stack, answers):
        self.proc.pid=41
        stack.enter_context(patch.object(C,"listen",return_value=False))
        stack.enter_context(patch.object(C,"memory",return_value=(12<<30,32<<30)))
        for part in ("EXE","WEIGHTS","ONEAPI"):
            stack.enter_context(patch.object(C,part,Mock(is_file=Mock(return_value=True))))
        lock=stack.enter_context(patch.object(C,"acquire_residency")).return_value
        release=stack.enter_context(patch.object(C,"release_residency"))
        launch=stack.enter_context(patch.object(C,"model_process",return_value=self.proc))
        owner=stack.enter_context(patch.object(C,"verified_model_owner",return_value=True))
        request=stack.enter_context(patch.object(C,"local_request",side_effect=answers))
        return lock,release,launch,owner,request

    def test_startup_checks_child_owner_and_authentication(self):
        with ExitStack() as stack:
            lock,release,launch,owner,request=self.model_start_stubs(stack,[
                (200,{"status":"ok"}),(401,{}),(200,{"data":[{"id":C.ALIAS}]})])
            port,proc,owned,_,secret=Manager.find_or_start(self.m)
        self.assertEqual((port,proc,owned),(C.CHILD,self.proc,lock))
        self.assertEqual(len(secret),48)
        owner.assert_called_once_with(C.CHILD,41)
        launch.assert_called_once_with(secret)
        self.assertNotIn("key",request.call_args_list[1].kwargs)
        self.assertEqual(request.call_args_list[2].kwargs["key"],secret)
        release.assert_not_called()

    def test_startup_refuses_child_without_authentication(self):
        with ExitStack() as stack:
            lock,release,_,_,request=self.model_start_stubs(stack,[(200,{"status":"ok"}),(200,{})])
            with self.assertRaisesRegex(ServiceError,"did not enforce"):
                Manager.find_or_start(self.m)
        self.assertEqual(request.call_count,2)
        self.assertTrue(self.proc.terminated)
        release.assert_called_once_with(lock)

    def test_unmanaged_listeners_are_not_borrowed(self):
        for port in (C.CPU_PORT,C.GPU_COMPAT):
            with self.subTest(port=port), patch.object(C,"listen",side_effect=lambda x: x==port), patch.object(C,"model_process") as launch:
                with self.assertRaises(Busy):
                    Manager.find_or_start(self.m)
                launch.assert_not_called()

    def test_web_owner_rejects_mismatched_pid_without_accessing_endpoint(self):
        with patch.object(C,"listener_identity",return_value=(123,456)), patch("service.subprocess.run") as inspect_process:
            self.assertIsNone(verified_managed_web("test-token",expected_pid=124))
            inspect_process.assert_not_called()

    def test_new_web_process_is_verified_before_readiness(self):
        p=Mock()
        p.pid=41
        p.poll.return_value=None
        observed=[]
        def matches(auth,expected_pid=None):
            observed.append((auth,expected_pid))
            return (41,100)
        with patch.object(C,"listen",side_effect=(False,True)), patch.object(C,"OPENCODE",Mock(is_file=Mock(return_value=True))), patch.object(C,"start_process",return_value=p), patch.object(C,"web_environment",return_value={}), patch.object(C,"lifecycle"), patch("service.verified_managed_web",side_effect=matches):
            self.m.start_web()
        self.assertEqual(observed,[("test-token",41)])
        self.assertEqual(self.m.opencode,"running")

    def test_two_requests_share_one_launch(self):
        one=self.stream();two=self.stream()
        self.assertTrue(self.model.started.wait(4))
        self.assertEqual(one.getresponse().status,200)
        self.assertEqual(two.getresponse().status,200)
        self.assertEqual(self.call("/_local/status")[1]["active"],2)
        self.assertEqual(self.launches,1)
        self.model.release.set();one.close();two.close()

if __name__=="__main__":unittest.main()
