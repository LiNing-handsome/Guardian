import ctypes
import json
import logging
import subprocess
from ctypes import wintypes
from pathlib import Path

from guardian.utils.platform_check import is_windows

LOG = logging.getLogger(__name__)
CIM_QUERY = """
$ErrorActionPreference = 'Stop'
function Read-Cim($name) {
    try { Get-CimInstance -ClassName $name -OperationTimeoutSec 3 -ErrorAction Stop }
    catch { }
}
$c = Read-Cim Win32_ComputerSystem | Select-Object -First 1
$p = Read-Cim Win32_Processor | Select-Object -First 1
$b = Read-Cim Win32_BIOS | Select-Object -First 1
$o = Read-Cim Win32_OperatingSystem | Select-Object -First 1
$board = Read-Cim Win32_BaseBoard | Select-Object -First 1
$product = Read-Cim Win32_ComputerSystemProduct | Select-Object -First 1
$g = @(Read-Cim Win32_VideoController | Select-Object Name,AdapterCompatibility,DriverVersion)
@{manufacturer=$c.Manufacturer;model=$c.Model;system_family=$c.SystemFamily;cpu_name=$p.Name;
  bios_version=$b.SMBIOSBIOSVersion; bios_release_date=if ($b.ReleaseDate) {$b.ReleaseDate.ToString('o')};
  system_sku=$c.SystemSKUNumber; system_product=$product.Name; windows_build=$o.BuildNumber;
  motherboard=@{manufacturer=$board.Manufacturer;product=$board.Product;version=$board.Version};
  cpu_nominal_max_clock_mhz=$p.MaxClockSpeed;windows_version=$o.Caption;gpu=$g} |
  ConvertTo-Json -Depth 4 -Compress
"""


class PerformanceInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "CommitTotal", "CommitLimit", "CommitPeak", "PhysicalTotal",
            "PhysicalAvailable", "SystemCache", "KernelTotal", "KernelPaged",
            "KernelNonpaged", "PageSize"
        )
    ] + [(name, wintypes.DWORD) for name in ("HandleCount", "ProcessCount", "ThreadCount")]


class PowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage"
        )
    ]


class ProcessCounters:
    def __init__(self) -> None:
        self.kernel = ctypes.WinDLL("kernel32")
        self.kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        self.kernel.GetProcessTimes.restype = wintypes.BOOL
        self.kernel.K32GetProcessMemoryInfo.argtypes = (
            wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD
        )
        self.kernel.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.CloseHandle.restype = wintypes.BOOL

    def read(self, pid: int) -> tuple[float | None, float | None, int | None]:
        # PROCESS_QUERY_LIMITED_INFORMATION grants access to the read-only timing query.
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None, None, None
        try:
            created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
            creation = cpu = rss = None
            if self.kernel.GetProcessTimes(handle, created, exited, kernel, user):
                creation_ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
                creation = (creation_ticks - 116_444_736_000_000_000) / 10_000_000
                ticks = sum((field.dwHighDateTime << 32) | field.dwLowDateTime for field in (kernel, user))
                cpu = ticks / 10_000_000
            memory = ProcessMemoryCounters()
            memory.cb = ctypes.sizeof(memory)
            if self.kernel.K32GetProcessMemoryInfo(handle, memory, memory.cb):
                rss = memory.WorkingSetSize
            return creation, cpu, rss
        finally:
            self.kernel.CloseHandle(handle)


def hardware_info() -> dict:
    return read_cim_script(CIM_QUERY, timeout=12)


def read_cim_script(script: str, timeout: float) -> dict:
    if not is_windows():
        return {}
    exe = Path(r"C:\Windows\System32")
    buffer = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer)):
        exe = Path(buffer.value)
    try:
        result = subprocess.run(
            [str(exe / "WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
             "-NonInteractive", "-Command",
             "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + script],
            capture_output=True, encoding="utf-8", timeout=timeout, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        LOG.warning("CIM hardware unavailable (%s)", type(error).__name__)
        return {}


def commit_memory() -> tuple[int | None, int | None]:
    if is_windows():
        info = PerformanceInfo()
        info.cb = ctypes.sizeof(info)
        try:
            if ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
                return info.CommitTotal * info.PageSize, info.CommitLimit * info.PageSize
        except OSError:
            pass
    return None, None


def ac_connected() -> bool | None:
    if is_windows():
        status = PowerStatus()
        try:
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                if status.ACLineStatus in (0, 1):
                    return bool(status.ACLineStatus)
        except OSError:
            pass
    return None
