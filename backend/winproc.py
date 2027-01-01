"""Which apps use the most CPU and memory.

Reads the whole process list in one system call. Opening every process, as
psutil has to, takes over a second of CPU time; this takes a few milliseconds.
"""
import ctypes
import os
import time
from collections import defaultdict
from ctypes import wintypes

SYSTEM_PROCESS_INFORMATION = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
TICKS_PER_SECOND = 10_000_000

FRIENDLY_NAMES = {
    "chrome": "Google Chrome",
    "code": "VS Code",
    "dwm": "Windows display (dwm)",
    "memory compression": "Windows compressed memory",
    "explorer": "Windows Explorer",
    "firefox": "Firefox",
    "msedge": "Microsoft Edge",
    "msedgewebview2": "Edge WebView",
    "msmpeng": "Windows Defender",
    "ms-teams": "Microsoft Teams",
    "svchost": "Windows services",
    "vmmem": "Virtual machine / WSL",
    "vmmemwsl": "WSL",
}


class _ProcessInfo(ctypes.Structure):
    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("NumberOfThreads", wintypes.ULONG),
        ("WorkingSetPrivateSize", ctypes.c_int64),
        ("HardFaultCount", wintypes.ULONG),
        ("NumberOfThreadsHighWatermark", wintypes.ULONG),
        ("CycleTime", ctypes.c_uint64),
        ("CreateTime", ctypes.c_int64),
        ("UserTime", ctypes.c_int64),
        ("KernelTime", ctypes.c_int64),
        ("NameLength", ctypes.c_ushort),  # in bytes
        ("NameMaximumLength", ctypes.c_ushort),
        ("NameBuffer", ctypes.c_void_p),
        ("BasePriority", ctypes.c_long),
        ("UniqueProcessId", ctypes.c_void_p),
    ]


_query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
_query.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
_query.restype = wintypes.ULONG


def _app_name(process: str) -> str:
    stem = process[:-4] if process.lower().endswith(".exe") else process
    return FRIENDLY_NAMES.get(stem.lower(), stem)


class AppUsage:
    def __init__(self):
        self._buffer = ctypes.create_string_buffer(1 << 20)
        self._times, self._read_at = {}, None

    def _processes(self):
        needed = wintypes.ULONG()
        while True:
            status = _query(SYSTEM_PROCESS_INFORMATION, self._buffer, len(self._buffer), ctypes.byref(needed))
            if status != STATUS_INFO_LENGTH_MISMATCH:
                break
            self._buffer = ctypes.create_string_buffer(needed.value + (1 << 16))
        if status:
            raise OSError(f"NtQuerySystemInformation failed with 0x{status:08X}")
        offset = 0
        while True:
            process = _ProcessInfo.from_buffer(self._buffer, offset)
            if process.UniqueProcessId:  # skips the idle process
                name = ctypes.wstring_at(process.NameBuffer, process.NameLength // 2) if process.NameBuffer else "?"
                yield (process.UniqueProcessId, process.CreateTime), name, process
            if not process.NextEntryOffset:
                return
            offset += process.NextEntryOffset

    def top(self, count: int = 5) -> dict | None:
        """Busiest apps since the previous call. The first call returns None."""
        now = time.perf_counter()
        times, cpu, memory = {}, defaultdict(int), defaultdict(int)
        for key, process_name, process in self._processes():
            name = _app_name(process_name)
            times[key] = process.UserTime + process.KernelTime
            cpu[name] += times[key] - self._times.get(key, times[key])
            memory[name] += process.WorkingSetPrivateSize
        previous, self._times, self._read_at = self._read_at, times, now
        if previous is None:
            return None
        available = (now - previous) * os.cpu_count() * TICKS_PER_SECOND

        def largest(usage):
            return sorted(usage.items(), key=lambda item: -item[1])[:count]

        return {
            "cpu": [{"name": n, "percent": round(ticks / available * 100, 1)} for n, ticks in largest(cpu)],
            "memory": [{"name": n, "bytes": size} for n, size in largest(memory)],
        }
