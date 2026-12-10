
"""Reserve the Windows GPU across interactive inference and the warm benchmark.

The benchmark already owns this named mutex. A dedicated thread keeps Win32
ownership so the broker can release its reservation from the idle/shutdown
thread without changing the benchmark code or any checkpoint fingerprints.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from threading import Event, Thread

BENCHMARK_MUTEX = r"Local\SiliconHandoffWarmBenchmarkV1"


class SlotUnavailable(RuntimeError):
    pass


class Reservation:
    def __init__(self, name=BENCHMARK_MUTEX):
        self._ready = Event()
        self._stop = Event()
        self._failure = None
        self._worker = Thread(target=self._own, args=(name,), daemon=True)
        self._worker.start()
        if not self._ready.wait(5):
            self.close()
            raise SlotUnavailable("Could not verify the shared GPU reservation.")
        if self._failure:
            self.close()
            raise SlotUnavailable(self._failure)

    def _own(self, name):
        handle = None
        owned = False
        try:
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
            k.CreateMutexW.restype = wintypes.HANDLE
            k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k.WaitForSingleObject.restype = wintypes.DWORD
            k.ReleaseMutex.argtypes = (wintypes.HANDLE,)
            k.ReleaseMutex.restype = wintypes.BOOL
            k.CloseHandle.argtypes = (wintypes.HANDLE,)
            k.CloseHandle.restype = wintypes.BOOL
            handle = k.CreateMutexW(None, False, name)
            if not handle:
                raise OSError("GPU reservation handle could not be opened")
            state = k.WaitForSingleObject(handle, 0)
            owned = state in (0, 0x80)
            if state == 258:
                self._failure = "A benchmark or another model owns the GPU reservation. Wait or unload it first."
            elif state == 0x80:
                self._failure = "A previous model left the GPU reservation unexpectedly. Verify it stopped before retrying."
            elif state != 0:
                raise OSError("GPU reservation was not verifiable")
            self._ready.set()
            if not self._failure:
                self._stop.wait()
        except (OSError, AttributeError):
            self._failure = "Windows could not verify the shared GPU reservation."
        finally:
            if handle:
                if owned:
                    k.ReleaseMutex(handle)
                k.CloseHandle(handle)
            self._ready.set()

    def close(self):
        self._stop.set()
        self._worker.join(5)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

