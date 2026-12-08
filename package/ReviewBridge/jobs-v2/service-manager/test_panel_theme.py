"""Verification for panel preferences and the real Tk entry point, without services."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_theme as theme

GUI_TEST = "--gui" in sys.argv
if GUI_TEST:
    sys.argv.remove("--gui")


def contrast(first, second):
    def luminance(color):
        def linear(value):
            value /= 255
            return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
        return sum(coefficient * linear(value) for coefficient, value in zip(
            (.2126, .7152, .0722), bytes.fromhex(color[1:]),
        ))
    high, low = sorted(map(luminance, (first, second)), reverse=True)
    return (high + .05) / (low + .05)


class ThemePreferencesTests(unittest.TestCase):
    def test_missing_malformed_and_unknown_fall_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / theme.PREFERENCE_NAME
            self.assertEqual("System", theme.read_preference(path))
            for invalid in (b"", b"\xff\xab", b"{", b'{"theme":"Blue"}', b"7", b'{"theme":[]}'):
                with self.subTest(invalid=invalid):
                    path.write_bytes(invalid)
                    self.assertEqual("System", theme.read_preference(path))

    def test_modes_persist_atomically_at_the_configured_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profile" / theme.PREFERENCE_NAME
            for mode in theme.MODES:
                theme.write_preference(path, mode)
                self.assertEqual(mode, theme.read_preference(path))
            self.assertEqual([path], list(path.parent.iterdir()))
            with self.assertRaises(ValueError):
                theme.write_preference(path, "Unknown")

    def test_interrupted_replacement_does_not_destroy_previous_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / theme.PREFERENCE_NAME
            theme.write_preference(path, "Dark")
            with mock.patch.object(theme.os, "replace", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    theme.write_preference(path, "Light")
            self.assertEqual("Dark", theme.read_preference(path))
            self.assertEqual([path], list(path.parent.iterdir()))

    @mock.patch.object(theme, "windows_high_contrast", return_value=False)
    @mock.patch.object(theme, "windows_app_mode", return_value="Dark")
    def test_system_moves_but_explicit_modes_override(self, registry, _high_contrast):
        self.assertEqual("Dark", theme.effective_theme("System"))
        self.assertEqual("Light", theme.effective_theme("Light"))
        registry.return_value = "Light"
        self.assertEqual("Light", theme.effective_theme("System"))
        self.assertEqual("Dark", theme.effective_theme("Dark"))

    @mock.patch.object(theme, "windows_high_contrast", return_value=True)
    def test_accessibility_theme_wins_over_mode(self, _):
        for mode in theme.MODES:
            self.assertEqual("Native", theme.effective_theme(mode))

    def test_text_and_focus_contrast(self):
        for name, p in theme.PALETTES.items():
            for ink, paper in (
                ("fg", "bg"), ("note", "bg"), ("fg", "control"),
                ("fg", "hover"), ("fg", "pressed"), ("disabled", "control"),
                ("fg", "field"), ("fg", "selected"), ("mark", "accent"),
            ):
                with self.subTest(theme=name, ink=ink, paper=paper):
                    self.assertGreaterEqual(contrast(p[ink], p[paper]), 4.5)
            self.assertGreaterEqual(contrast(p["accent"], p["control"]), 3)

    def test_dwm_uses_colorref_channel_order(self):
        self.assertEqual(0x563412, theme._colorref("#123456"))

    @unittest.skipUnless(sys.platform == "win32", "Windows settings are not present")
    def test_reads_windows_color_preferences(self):
        self.assertIn(theme.windows_app_mode(), ("Light", "Dark"))
        self.assertIsInstance(theme.windows_high_contrast(), bool)


@unittest.skipUnless(GUI_TEST, "add --gui for an isolated desktop smoke test")
class ThemePanelTests(unittest.TestCase):
    def test_tk_entry_point_with_fake_service_status_and_live_scheme_change(self):
        import control
        import tkinter as tk
        from tkinter import ttk

        def all_children(widget):
            for child in widget.winfo_children():
                yield child
                yield from all_children(child)

        def run_preview(root):
            try:
                root.geometry("640x435")
                root.update_idletasks()
                style = ttk.Style(root)
                radios = {child.cget("text"): child for child in all_children(root)
                          if isinstance(child, ttk.Radiobutton)}
                self.assertEqual(set(theme.MODES), set(radios))
                # Light follows the simulated Windows app mode initially.
                self.assertTrue(radios["System"].instate(["selected"]))
                self.assertEqual(theme.PALETTES["Light"]["bg"], root.cget("background"))
                radios["Dark"].invoke()
                self.assertTrue(radios["Dark"].instate(["selected"]))
                self.assertEqual(theme.PALETTES["Dark"]["bg"], root.cget("background"))
                self.assertEqual(theme.PALETTES["Dark"]["fg"], style.lookup("TLabel", "foreground"))
                self.assertEqual(theme.PALETTES["Dark"]["field"], style.lookup("TSpinbox", "fieldbackground"))
                self.assertEqual("Dark", theme.read_preference(preference))
                radios["Light"].invoke()
                self.assertEqual("Light", theme.read_preference(preference))
                win_mode.return_value = "Dark"
                root.after(20, root.quit)
                original_loop(root)
                self.assertEqual(theme.PALETTES["Light"]["bg"], root.cget("background"))
                win_mode.return_value = "Light"
                radios["System"].invoke()
                self.assertEqual(theme.PALETTES["Light"]["bg"], root.cget("background"))
                win_mode.return_value = "Dark"
                root.after(theme._POLL_MS + 35, root.quit)
                original_loop(root)
                self.assertEqual(theme.PALETTES["Dark"]["bg"], root.cget("background"))
                self.assertEqual("System", theme.read_preference(preference))
                widgets = (
                    child for child in all_children(root)
                    if isinstance(child, (ttk.Button, ttk.Checkbutton, ttk.Radiobutton, ttk.Spinbox))
                )
                for child in widgets:
                    with self.subTest(widget=str(child)):
                        self.assertTrue(child.winfo_ismapped())
                        self.assertGreaterEqual(child.winfo_width(), child.winfo_reqwidth())
                        self.assertGreaterEqual(child.winfo_height(), child.winfo_reqheight())
                        x = child.winfo_rootx() - root.winfo_rootx()
                        y = child.winfo_rooty() - root.winfo_rooty()
                        self.assertLessEqual(x + child.winfo_width(), root.winfo_width())
                        self.assertLessEqual(y + child.winfo_height(), root.winfo_height())
            finally:
                root.destroy()

        original_loop = tk.Tk.mainloop
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            preference = home / theme.PREFERENCE_NAME
            with (
                mock.patch.object(control.C, "HOME", home),
                mock.patch.object(control, "status", return_value=None),
                mock.patch.object(control, "start_all") as start,
                mock.patch.object(theme, "windows_high_contrast", return_value=False),
                mock.patch.object(theme, "windows_app_mode", return_value="Light") as win_mode,
                mock.patch.object(theme, "_POLL_MS", 85),
                mock.patch.object(tk.Tk, "mainloop", run_preview),
            ):
                control.ui()
                start.assert_not_called()


    def test_service_actions_are_not_dropped_during_status_or_startup(self):
        import control
        import tkinter as tk
        from tkinter import ttk

        def find_button(widget, label):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Button) and child.cget("text") == label:
                    return child
                match = find_button(child, label)
                if match is not None:
                    return match
            return None

        original_loop = tk.Tk.mainloop

        def wait_until(root, condition):
            deadline = time.monotonic() + 3
            while not condition() and time.monotonic() < deadline:
                root.after(10, root.quit)
                original_loop(root)
            self.assertTrue(condition(), "Tk did not reach the expected state")

        for auto in (False, True):
            with self.subTest(autostart=auto), tempfile.TemporaryDirectory() as folder:
                entered, release, started = (threading.Event() for _ in range(3))
                calls = []

                def slow_status():
                    calls.append("status")
                    entered.set()
                    release.wait(4)
                    return None

                def start_service():
                    calls.append("start")
                    started.set()
                    return None

                def run_preview(root):
                    root.withdraw()
                    try:
                        start = find_button(root, "Start services")
                        stop = find_button(root, "Stop services")
                        self.assertIsNotNone(start)
                        self.assertIsNotNone(stop)
                        if not auto:
                            wait_until(root, entered.is_set)
                            self.assertTrue(start.instate(["!disabled"]))
                            start.invoke()
                            self.assertTrue(start.instate(["disabled"]))
                            self.assertTrue(stop.instate(["disabled"]))
                            stop.invoke()
                            self.assertFalse(started.is_set())
                            release.set()
                        wait_until(root, lambda: started.is_set() and start.instate(["!disabled"]))
                        self.assertEqual(["start"] if auto else ["status", "start"],
                                         calls[:1 if auto else 2])
                    finally:
                        release.set()
                        for callback in root.tk.splitlist(root.tk.call("after", "info")):
                            root.after_cancel(callback)
                        root.destroy()

                with (
                    mock.patch.object(control.C, "HOME", Path(folder)),
                    mock.patch.object(control, "status", side_effect=slow_status),
                    mock.patch.object(control, "start_all", side_effect=start_service) as start,
                    mock.patch.object(control, "stop_all") as stop,
                    mock.patch.object(tk.Tk, "mainloop", run_preview),
                ):
                    control.ui(start_on_open=auto)
                    start.assert_called_once_with()
                    stop.assert_not_called()


    def test_idle_settings_wait_for_verified_status_and_keep_saved_values(self):
        import control
        import tkinter as tk
        from tkinter import ttk

        entered, release, saved = (threading.Event() for _ in range(3))
        original_loop = tk.Tk.mainloop
        state = dict(service=control.C.MARKER, broker_pid=123, model_state="unloaded",
                     opencode="running", active=0, idle_for_seconds=0, idle_seconds=1200,
                     idle_mode="fixed", requested_seconds=1200, cap_minutes=24,
                     learned_gaps=0, available_gib=12)

        def read_status():
            if not entered.is_set():
                entered.set()
                release.wait(4)
                raise control.ServiceError("Temporary status failure.")
            return state

        def update_settings(_command, _body):
            saved.set()
            return state

        def children(widget):
            for child in widget.winfo_children():
                yield child
                yield from children(child)

        def run_preview(root):
            def wait(condition):
                deadline = time.monotonic() + 4
                while not condition() and time.monotonic() < deadline:
                    root.after(10, root.quit)
                    original_loop(root)
                self.assertTrue(condition(), "Tk did not reach the expected state")

            root.withdraw()
            try:
                widgets = list(children(root))
                buttons = {w.cget("text"): w for w in widgets if isinstance(w, ttk.Button)}
                save = buttons["Save"]
                spins = [w for w in widgets if isinstance(w, ttk.Spinbox)]
                adapt = next(w for w in widgets if isinstance(w, ttk.Checkbutton))
                wait(entered.is_set)
                self.assertTrue(buttons["Start services"].instate(["!disabled"]))
                for field in (save, adapt, *spins):
                    self.assertTrue(field.instate(["disabled"]))
                save.invoke()
                require.assert_not_called()
                release.set()
                messages = [w for w in widgets if isinstance(w, ttk.Label) and w.cget("textvariable")]
                wait(lambda: any(w.getvar(w.cget("textvariable")) == "Temporary status failure."
                                 for w in messages))
                self.assertTrue(save.instate(["disabled"]))
                wait(lambda: save.instate(["!disabled"]))
                self.assertEqual(["1200", "24"], [spin.get() for spin in spins])
                self.assertTrue(adapt.instate(["!selected"]))
                spins[0].set("1300")
                save.invoke()
                wait(saved.is_set)
            finally:
                release.set()
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(control.C, "HOME", Path(folder)),
            mock.patch.object(control, "status", side_effect=read_status),
            mock.patch.object(control, "start_broker") as start,
            mock.patch.object(control, "require", side_effect=update_settings) as require,
            mock.patch.object(tk.Tk, "mainloop", run_preview),
        ):
            control.ui()
            start.assert_not_called()
            require.assert_called_once_with("/_local/settings", {
                "mode": "fixed", "seconds": 1300, "minutes_max": 24, "expected_broker_pid": 123,
            })

    def test_queued_idle_save_is_cancelled_if_poll_does_not_confirm_owner(self):
        import control
        import tkinter as tk
        from tkinter import ttk

        original_loop = tk.Tk.mainloop
        state = dict(service=control.C.MARKER, broker_pid=123, model_state="unloaded",
                     opencode="running", active=0, idle_for_seconds=0, idle_seconds=1200,
                     idle_mode="fixed", requested_seconds=1200, cap_minutes=24,
                     learned_gaps=0, available_gib=12)
        replacement = dict(state, broker_pid=124, requested_seconds=900)

        def children(widget):
            for child in widget.winfo_children():
                yield child
                yield from children(child)

        for outcome in ("replacement", "stopped", "error"):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as folder:
                enter_poll, release_poll = threading.Event(), threading.Event()
                responses = iter((state, outcome))
                def read_status():
                    item = next(responses, state)
                    if isinstance(item, dict):
                        return item
                    enter_poll.set()
                    release_poll.wait(4)
                    if item == "error":
                        raise control.ServiceError("Temporary status failure.")
                    return replacement if item == "replacement" else None

                def preview(root):
                    def wait(condition):
                        deadline = time.monotonic() + 4
                        while not condition() and time.monotonic() < deadline:
                            root.after(10, root.quit)
                            original_loop(root)
                        self.assertTrue(condition(), "Tk did not reach the expected state")

                    root.withdraw()
                    try:
                        widgets = list(children(root))
                        save = next(w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == "Save")
                        idle = next(w for w in widgets if isinstance(w, ttk.Spinbox))
                        labels = [w for w in widgets if isinstance(w, ttk.Label) and w.cget("textvariable")]
                        wait(lambda: enter_poll.is_set() and save.instate(["!disabled"]))
                        self.assertEqual("1200", idle.get())
                        idle.set("1300")
                        save.invoke()
                        self.assertTrue(save.instate(["disabled"]))
                        release_poll.set()
                        wait(lambda: any(w.getvar(w.cget("textvariable")).startswith("Idle settings were not saved.")
                                         for w in labels))
                        require.assert_not_called()
                        if outcome == "replacement":
                            self.assertEqual("900", idle.get())
                            self.assertTrue(save.instate(["!disabled"]))
                        else:
                            self.assertTrue(save.instate(["disabled"]))
                    finally:
                        release_poll.set()
                        for callback in root.tk.splitlist(root.tk.call("after", "info")):
                            root.after_cancel(callback)
                        root.destroy()

                with (
                    mock.patch.object(control.C, "HOME", Path(folder)),
                    mock.patch.object(control, "status", side_effect=read_status),
                    mock.patch.object(control, "require") as require,
                    mock.patch.object(tk.Tk, "mainloop", preview),
                ):
                    control.ui()
                    require.assert_not_called()


if __name__ == "__main__":
    unittest.main()
