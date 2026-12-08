"""Theme selection for the Tk panel. No service calls or OS setting writes."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile

MODES = ("System", "Light", "Dark")
PREFERENCE_NAME = "control-panel-theme.json"
_POLL_MS = 1100
_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"

# Microsoft DWMWINDOWATTRIBUTE / SPI_GETHIGHCONTRAST (no private Win32 calls).
_IMMERSIVE_DARK = 20
_CAPTION_COLOR = 35
_TEXT_COLOR = 36
_DEFAULT_COLOR = 0xFFFFFFFF


class _HighContrast(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("dwFlags", wintypes.DWORD),
        ("scheme", wintypes.LPWSTR),
    ]


PALETTES = {
    "Light": {
        "bg": "#F3F6FA", "fg": "#182632", "note": "#3E5368",
        "control": "#E6EDF4", "field": "#FFFFFF", "line": "#74879A",
        "hover": "#D6E6F5", "pressed": "#C4DDF2", "accent": "#075AA9",
        "selected": "#D0E5FB", "disabled": "#536679", "mark": "#FFFFFF",
    },
    "Dark": {
        "bg": "#111B25", "fg": "#EDF5FF", "note": "#B2C5DA",
        "control": "#24364A", "field": "#172535", "line": "#6A8299",
        "hover": "#344D67", "pressed": "#3B5877", "accent": "#96C8FF",
        "selected": "#2D4D6D", "disabled": "#A3B5CA", "mark": "#142536",
    },
}


def read_preference(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            data = json.loads(stream.read(512))
        if isinstance(data, dict) and data.get("theme") in MODES:
            return data["theme"]
    except (OSError, ValueError, RecursionError):
        pass
    return "System"


def write_preference(path: Path, mode: str) -> None:
    if mode not in MODES:
        raise ValueError("Unknown theme")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=".panel-theme-", delete=False,
        ) as stream:
            temp = Path(stream.name)
            json.dump({"theme": mode}, stream)
            stream.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def windows_app_mode() -> str:
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
                value, kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
            if kind == winreg.REG_DWORD and value == 0:
                return "Dark"
        except OSError:
            pass
    return "Light"


def windows_high_contrast() -> bool:
    if os.name != "nt":
        return False
    try:
        value = _HighContrast()
        value.cbSize = ctypes.sizeof(value)
        query = ctypes.windll.user32.SystemParametersInfoW
        query.argtypes = (wintypes.UINT, wintypes.UINT, wintypes.LPVOID, wintypes.UINT)
        query.restype = wintypes.BOOL
        return bool(query(0x0042, value.cbSize, ctypes.byref(value), 0) and value.dwFlags & 1)
    except (AttributeError, OSError):
        return False


def effective_theme(mode: str) -> str:
    if windows_high_contrast():
        return "Native"
    return mode if mode in PALETTES else windows_app_mode()


def _colorref(css_color: str) -> int:
    red, green, blue = bytes.fromhex(css_color.removeprefix("#"))
    return red | (green << 8) | (blue << 16)


def apply_title_bar(root, name: str) -> None:
    if os.name != "nt" or not root.winfo_ismapped():
        return
    try:
        get_ancestor = ctypes.windll.user32.GetAncestor
        get_ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
        get_ancestor.restype = wintypes.HWND
        # Tk's client HWND is a child of the actual decorated top-level frame.
        window = get_ancestor(root.winfo_id(), 2) or root.winfo_id()
        apply = ctypes.windll.dwmapi.DwmSetWindowAttribute
        apply.argtypes = (wintypes.HWND, wintypes.DWORD, wintypes.LPCVOID, wintypes.DWORD)
        apply.restype = ctypes.c_long

        def set_attribute(attribute, value):
            apply(window, attribute, ctypes.byref(value), ctypes.sizeof(value))

        set_attribute(_IMMERSIVE_DARK, wintypes.BOOL(name == "Dark"))
        # The immersive flag alone follows the Windows setting, so set explicit
        # caption colors too (supported on Windows 11). Native contrast wins.
        palette = PALETTES.get(name)
        caption = _colorref(palette["bg"]) if palette else _DEFAULT_COLOR
        text = _colorref(palette["fg"]) if palette else _DEFAULT_COLOR
        set_attribute(_CAPTION_COLOR, wintypes.DWORD(caption))
        set_attribute(_TEXT_COLOR, wintypes.DWORD(text))
    except (AttributeError, OSError):
        # Older Windows versions, or DWM not available: still theme the client.
        pass


class PanelTheme:
    def __init__(self, root, preference: Path, report):
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        self.preference = preference
        self.report = report
        self.choice = tk.StringVar(master=root, value=read_preference(preference))
        self.style = ttk.Style(root)
        self.native_style = self.style.theme_use()
        self.native_bg = root.cget("background")
        self.active = None
        self.refresh()
        root.bind("<Map>", self._mapped, add="+")
        root.after(_POLL_MS, self._poll)

    def _mapped(self, event):
        if event.widget is self.root:
            apply_title_bar(self.root, self.active)

    def _poll(self):
        self.refresh()
        self.root.after(_POLL_MS, self._poll)

    def select(self):
        self.refresh()
        try:
            write_preference(self.preference, self.choice.get())
        except OSError:
            self.report("Theme applied, but the preference could not be saved.")

    def refresh(self):
        appearance = effective_theme(self.choice.get())
        if appearance == self.active:
            return
        self.active = appearance
        if appearance == "Native" or "clam" not in self.style.theme_names():
            self.style.theme_use(self.native_style)
            self.root.configure(background=self.native_bg)
        else:
            self.style.theme_use("clam")
            self._set_styles(PALETTES[appearance])
        apply_title_bar(self.root, appearance)

    def _set_styles(self, p):
        s = self.style
        bg, fg, line = p["bg"], p["fg"], p["line"]
        self.root.configure(background=bg)
        for widget in ("TFrame", "TLabel", "TLabelframe", "TLabelframe.Label"):
            s.configure(widget, background=bg, foreground=fg)
        s.configure("PanelNote.TLabel", background=bg, foreground=p["note"])
        s.configure("TLabelframe", bordercolor=line, lightcolor=line, darkcolor=line)
        s.configure("TButton", background=p["control"], foreground=fg, bordercolor=line,
                    lightcolor=p["control"], darkcolor=p["control"], focuscolor=p["accent"])
        s.map("TButton",
              background=[("disabled", p["control"]), ("pressed", p["pressed"]), ("active", p["hover"])],
              foreground=[("disabled", p["disabled"])],
              bordercolor=[("focus", p["accent"])],
              lightcolor=[("pressed", p["pressed"]), ("active", p["hover"])],
              darkcolor=[("pressed", p["pressed"]), ("active", p["hover"])])
        for widget in ("TCheckbutton", "TRadiobutton"):
            s.configure(widget, background=bg, foreground=fg, focuscolor=p["accent"],
                        indicatorbackground=p["field"], indicatorforeground=p["mark"],
                        indicatorcolor=p["field"], bordercolor=line, lightcolor=line, darkcolor=line)
            s.map(widget, background=[("active", p["hover"])],
                  foreground=[("disabled", p["disabled"])],
                  indicatorbackground=[("selected", p["accent"])],
                  indicatorcolor=[("selected", p["accent"])])
        s.configure("TSpinbox", background=p["control"], fieldbackground=p["field"],
                    foreground=fg, arrowcolor=fg, insertcolor=fg,
                    selectbackground=p["selected"], selectforeground=fg,
                    bordercolor=line, lightcolor=p["field"], darkcolor=p["field"])
        s.map("TSpinbox", background=[("active", p["hover"])],
              fieldbackground=[("disabled", p["control"]), ("readonly", p["control"])],
              foreground=[("disabled", p["disabled"])],
              bordercolor=[("focus", p["accent"])])
