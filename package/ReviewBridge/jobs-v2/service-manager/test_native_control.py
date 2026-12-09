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
                                             opencode="running", internal_field=123)
            self.assertEqual(native.execute("status"), {"broker_pid": 9, "opencode": "running"})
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
