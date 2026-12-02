import ctypes
import time
from ctypes import wintypes

from guardian.utils.platform_check import is_windows


class CounterValue(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class DiskActivity:
    def __enter__(self):
        self.query = wintypes.HANDLE()
        self.counter = wintypes.HANDLE()
        self.retry_at = time.monotonic() + 5
        try:
            self.pdh = ctypes.windll.pdh if is_windows() else None
        except OSError:
            self.pdh = None
        if self.pdh and self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) == 0:
            self.pdh.PdhAddEnglishCounterW(
                self.query, r"\PhysicalDisk(_Total)\% Idle Time", None, ctypes.byref(self.counter)
            )
            if self.counter:
                self.pdh.PdhCollectQueryData(self.query)
        return self

    def read(self) -> float | None:
        if self.counter and self.pdh.PdhCollectQueryData(self.query) == 0:
            value = CounterValue()
            result = self.pdh.PdhGetFormattedCounterValue(
                self.counter, 0x200, None, ctypes.byref(value)
            )
            if result == 0 and value.status in (0, 1) and 0 <= value.value <= 100:
                return 100 - value.value
        if time.monotonic() >= self.retry_at:
            self.__exit__()
            self.__enter__()
        return None

    def __exit__(self, *exc) -> None:
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = self.counter = None
