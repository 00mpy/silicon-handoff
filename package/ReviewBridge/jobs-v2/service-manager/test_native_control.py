"""Tests the optional WPF command adapter without a real broker or model."""
import io
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_control as native
import service


class NativeControl(unittest.TestCase):
    def test_quiet_when_no_broker_listens(self):
        with patch.object(native.control.C, "listen", return_value=False), \
             patch.object(native.control, "status") as status:
            self.assertEqual(native.execute("status"), {})
            status.assert_not_called()

    def test_status_copies_only_expected_fields_and_never_creates_key(self):
        with TemporaryDirectory() as d, patch.object(native.control.C, "listen", return_value=True), \
             patch.object(native.control.C, "HOME", Path(d)), patch.object(native.control.C, "token") as create, \
             patch.object(native.control.C, "local_request") as request:
            with self.assertRaises(native.control.ServiceError):
                native.execute("status")
            create.assert_not_called()
            request.assert_not_called()
            self.assertEqual(list(Path(d).iterdir()), [])
            (Path(d) / "broker-token.txt").write_text("A"*48, encoding="ascii")
            request.return_value = 200, dict(service=native.control.C.MARKER, api=1, broker_pid=9,
                                             opencode="running", model="bonsai-2.5-27b", internal_field=123)
            self.assertEqual(native.execute("status"), {"broker_pid": 9, "opencode": "running", "model": "bonsai-2.5-27b"})
            create.assert_not_called()
            request.return_value = 200, dict(service="wrong-service", broker_pid=9, api=1)
            with self.assertRaises(native.control.ServiceError):
                native.execute("status")

    def test_one_stdio_worker_retains_cache_and_reverifies_new_owner(self):
        c = native.control.C
        current = [(31, 1)]
        def request(*args, **kwargs):
            connection = c.broker_connection(3)
            connection.close()
            owner = current[0][0]
            if request.calls == 1:
                current[0] = (32, 2)
            request.calls += 1
            return 200, dict(service=c.MARKER, api=1, broker_pid=owner)
        request.calls = 0
        line = b'{"command":"status","settings":null}\n'
        replies = io.StringIO()
        with TemporaryDirectory() as d, patch.object(c, "HOME", Path(d)), \
             patch.object(c, "listen", return_value=True), \
             patch.object(c, "listener_identity", side_effect=lambda _: current[0]), \
             patch.object(c, "_matches_broker_process", return_value=True) as verify, \
             patch.object(c, "_VERIFIED", {}), patch.object(c, "local_request", side_effect=request), \
             patch.object(c.http.client, "HTTPConnection"):
            (Path(d) / "broker-token.txt").write_text("A"*48, encoding="ascii")
            native.serve(io.BytesIO(line*3), replies)
        self.assertEqual([json.loads(row)["broker_pid"] for row in replies.getvalue().splitlines()], [31,31,32])
        self.assertEqual([call.args[0] for call in verify.call_args_list], [31,32])

    def test_oversized_stdio_message_does_not_dispatch(self):
        with patch.object(native, "execute") as execute:
            replies = io.StringIO()
            native.serve(io.BytesIO(b"x"*4100+b"\n"), replies)
            self.assertIn("error", json.loads(replies.getvalue()))
            execute.assert_not_called()

    def test_save_uses_expected_owner_inside_the_request(self):
        expected = dict(mode="fixed", seconds=480, minutes_max=15, expected_broker_pid=31)
        with patch.object(native, "read_status", return_value={"broker_pid": 31}), \
             patch.object(native.control, "require") as write:
            native.execute("save", json.dumps(expected).encode())
            write.assert_called_once_with("/_local/settings", expected)

    def test_refuse_replacement_owner(self):
        stale = dict(mode="fixed", seconds=480, minutes_max=15, expected_broker_pid=31)
        with patch.object(native, "read_status", return_value={"broker_pid": 32}), \
             patch.object(native.control, "require") as write:
            with self.assertRaises(native.control.ServiceError):
                native.execute("save", json.dumps(stale).encode())
            write.assert_not_called()

    def test_apex_save_translates_only_the_supported_field_set(self):
        expected = dict(mode="fixed", seconds=480, minutes_max=15, expected_broker_pid=31)
        after = dict(broker_pid=31, idle_mode="fixed", requested_seconds=480, cap_minutes=15)
        with patch.object(native, "_expected_service", native._APEX_MARKER), \
             patch.object(native, "read_status", side_effect=[{"broker_pid": 31}, after]), \
             patch.object(native.control, "require", return_value=after) as write:
            self.assertEqual(native.execute("save", json.dumps(expected).encode()), after)
            write.assert_called_once_with("/_local/settings", dict(mode="fixed", seconds=480, minutes_max=15))

    def test_apex_save_detects_owner_change_during_acknowledgement(self):
        expected = dict(mode="fixed", seconds=480, minutes_max=15, expected_broker_pid=31)
        with patch.object(native, "_expected_service", native._APEX_MARKER), \
             patch.object(native, "read_status", side_effect=[{"broker_pid": 31}, {"broker_pid": 32}]), \
             patch.object(native.control, "require", return_value={"broker_pid": 32}):
            with self.assertRaises(native.control.ServiceError):
                native.execute("save", json.dumps(expected).encode())

    def test_live_inference_blocks_destructive_control_actions(self):
        with patch.object(native, "read_status", return_value={"broker_pid": 31, "active": 1}), \
             patch.object(native.control, "require") as mutate, \
             patch.object(native.control, "stop_all") as stop:
            for action in ("stop", "restart", "release"):
                with self.assertRaises(native.control.ServiceError):
                    native.execute(action)
            mutate.assert_not_called()
            stop.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "The local review bridge uses Windows byte locks.")
    def test_apex_respects_bridge_byte_lock_between_inference_requests(self):
        import msvcrt
        with TemporaryDirectory() as d, patch.object(native, "_expected_service", native._APEX_MARKER), \
             patch.object(native.control.C, "JOBS", Path(d)), \
             patch.object(native.control, "stop_all") as stop:
            path = Path(d) / "active.lock"
            path.write_bytes(b".")
            with path.open("r+b") as f:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                try:
                    with self.assertRaises(native.control.ServiceError):
                        native.execute("stop")
                    stop.assert_not_called()
                finally:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            with native.idle_bridge():
                self.assertTrue(path.is_file())

    def test_borrowed_model_release_is_not_reported_as_stopped(self):
        before = {"broker_pid": 31, "model_state": "borrowed"}
        with patch.object(native, "read_status", return_value=before), \
             patch.object(native.control, "require"):
            result = native.execute("release")
            self.assertEqual(result["model_state"], "borrowed")
            self.assertIn("not stopped", result["message"])


    def test_web_launch_uses_only_the_verified_loopback_url_and_existing_key(self):
        c = native.control.C
        state = {"broker_pid": 9, "opencode": "running", "active": 1}
        with TemporaryDirectory() as d, patch.object(c, "HOME", Path(d)), \
             patch.object(c, "listen", return_value=True), \
             patch.object(c, "local_request", return_value=(200, dict(state, service=c.MARKER, api=1))) as request, \
             patch.object(c, "token") as create, \
             patch.object(service, "verified_managed_web", return_value=(42, 1)) as verify, \
             patch.object(native.os, "startfile", create=True) as launch, \
             patch.object(native.control, "start_all") as start, \
             patch.object(native.control, "stop_all") as stop, \
             patch.object(native.control, "open_terminal") as terminal:
            key = "A" * 48
            (Path(d) / "broker-token.txt").write_text(key + "\n", encoding="ascii")
            self.assertEqual(native.reply("web", None), state)
            request.assert_called_once_with(c.PORT, "/_local/status", key=key)
            verify.assert_called_once_with(key)
            launch.assert_called_once_with(f"http://127.0.0.1:{c.WEB}/")
            create.assert_not_called()
            start.assert_not_called()
            stop.assert_not_called()
            terminal.assert_not_called()

    def test_web_launch_fails_closed_for_stopped_or_mismatched_service(self):
        c = native.control.C
        with TemporaryDirectory() as d, patch.object(c, "HOME", Path(d)), \
             patch.object(c, "listen", return_value=False) as listening, \
             patch.object(c, "local_request") as request, \
             patch.object(service, "verified_managed_web", return_value=None) as verify, \
             patch.object(native.os, "startfile", create=True) as launch, \
             patch.object(c, "token") as create:
            self.assertIn("Start the local services", native.reply("web", None)["error"])
            request.assert_not_called()
            verify.assert_not_called()
            listening.return_value = True
            self.assertIn("No existing control key", native.reply("web", None)["error"])
            self.assertEqual(list(Path(d).iterdir()), [])
            (Path(d) / "broker-token.txt").write_text("A" * 48, encoding="ascii")
            request.return_value = 200, dict(service="unrelated", api=1, broker_pid=1, opencode="running")
            self.assertIn("local service identity", native.reply("web", None)["error"])
            verify.assert_not_called()
            request.return_value = 200, dict(service=c.MARKER, api=1, broker_pid=1, opencode="running")
            self.assertIn("Could not verify", native.reply("web", None)["error"])
            verify.assert_called_once_with("A" * 48)
            launch.assert_not_called()
            create.assert_not_called()

    def test_reject_unexpected_settings_and_commands(self):
        base = dict(mode="fixed", seconds=480, minutes_max=15, expected_broker_pid=31)
        invalid = [b"", b"["*4097]
        for field, value in (("seconds", 9999), ("minutes_max", True), ("mode", []),
                             ("extra", 1), ("expected_broker_pid", 0)):
            invalid.append(json.dumps(dict(base, **{field:value})).encode())
        for value in invalid:
            with self.assertRaises(native.control.ServiceError):
                native.execute("save", value)
        with self.assertRaises(native.control.ServiceError):
            native.execute("unknown")


if __name__ == "__main__":
    unittest.main()
