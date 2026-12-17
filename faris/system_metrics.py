"""Real, local-only system metrics for the Home dashboard.

No network calls, no telemetry: CPU and memory come from Windows APIs via
ctypes, network throughput comes from the Windows interface table. Values are
returned as ``None`` when a metric is not available on the current platform
or needs a second sample; callers must display "unavailable" rather than
inventing numbers.
"""
from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass

_IF_TYPE_SOFTWARE_LOOPBACK = 24
_IF_OPER_STATUS_UP = 1


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32)]

    def value(self) -> int:
        return (self.dwHighDateTime << 32) | self.dwLowDateTime


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", ctypes.c_wchar * 256),
        ("dwIndex", ctypes.c_uint32),
        ("dwType", ctypes.c_uint32),
        ("dwMtu", ctypes.c_uint32),
        ("dwSpeed", ctypes.c_uint32),
        ("dwPhysAddrLen", ctypes.c_uint32),
        ("bPhysAddr", ctypes.c_ubyte * 8),
        ("dwAdminStatus", ctypes.c_uint32),
        ("dwOperStatus", ctypes.c_uint32),
        ("dwLastChange", ctypes.c_uint32),
        ("dwInOctets", ctypes.c_uint32),
        ("dwInUcastPkts", ctypes.c_uint32),
        ("dwInNUcastPkts", ctypes.c_uint32),
        ("dwInDiscards", ctypes.c_uint32),
        ("dwInErrors", ctypes.c_uint32),
        ("dwInUnknownProtos", ctypes.c_uint32),
        ("dwOutOctets", ctypes.c_uint32),
        ("dwOutUcastPkts", ctypes.c_uint32),
        ("dwOutNUcastPkts", ctypes.c_uint32),
        ("dwOutDiscards", ctypes.c_uint32),
        ("dwOutErrors", ctypes.c_uint32),
        ("dwOutQLen", ctypes.c_uint32),
        ("dwDescrLen", ctypes.c_uint32),
        ("bDescr", ctypes.c_ubyte * 256),
    ]


@dataclass
class Snapshot:
    cpu_percent: float | None = None
    ram_percent: float | None = None
    ram_used_gb: float | None = None
    ram_total_gb: float | None = None
    net_down_bps: float | None = None
    net_up_bps: float | None = None
    source: str = ""

    def as_dict(self) -> dict:
        return {
            "cpu_percent": self.cpu_percent,
            "ram_percent": self.ram_percent,
            "ram_used_gb": self.ram_used_gb,
            "ram_total_gb": self.ram_total_gb,
            "net_down_bps": self.net_down_bps,
            "net_up_bps": self.net_up_bps,
            "source": self.source,
        }


class SystemMetrics:
    """Stateful sampler: CPU and network rates are deltas between calls."""

    def __init__(self):
        self._is_windows = sys.platform == "win32"
        self._last_time: float | None = None
        self._last_cpu: tuple[int, int] | None = None  # (idle, total)
        self._last_net: tuple[int, int] | None = None  # (in, out)
        self.source = "windows-api" if self._is_windows else ""
        self._psutil = None
        try:  # Optional: used only if already installed by the user.
            import psutil  # type: ignore
            self._psutil = psutil
            self.source = "psutil"
        except Exception:  # noqa: BLE001
            self._psutil = None

    # ── Windows API helpers ─────────────────────────────────────────────────
    def _read_cpu_times(self) -> tuple[int, int] | None:
        if not self._is_windows:
            return None
        try:
            idle, kernel, user = (_FILETIME(), _FILETIME(), _FILETIME())
            ok = ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
            if not ok:
                return None
            total = kernel.value() + user.value()
            return idle.value(), total
        except Exception:  # noqa: BLE001
            return None

    def _read_ram(self) -> tuple[float | None, float | None, float | None]:
        if self._is_windows:
            try:
                mem = _MEMORYSTATUSEX()
                mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                    total = float(mem.ullTotalPhys)
                    avail = float(mem.ullAvailPhys)
                    if total > 0:
                        used = total - avail
                        return (used / total * 100.0, used / (1024 ** 3),
                                total / (1024 ** 3))
            except Exception:  # noqa: BLE001
                pass
        if self._psutil is not None:
            try:
                vm = self._psutil.virtual_memory()
                return (float(vm.percent), float(vm.used) / (1024 ** 3),
                        float(vm.total) / (1024 ** 3))
            except Exception:  # noqa: BLE001
                return None, None, None
        return None, None, None

    def _read_net_counters(self) -> tuple[int, int] | None:
        if self._is_windows:
            try:
                iphlpapi = ctypes.windll.iphlpapi
                size = ctypes.c_uint32(0)
                # First call asks for the required buffer size.
                ret = iphlpapi.GetIfTable(None, ctypes.byref(size), False)
                if size.value < 4:
                    return None
                buf = ctypes.create_string_buffer(size.value)
                ret = iphlpapi.GetIfTable(buf, ctypes.byref(size), False)
                if ret != 0:
                    return None
                count = ctypes.c_uint32.from_buffer_copy(buf.raw[:4]).value
                row_size = ctypes.sizeof(_MIB_IFROW)
                total_in = 0
                total_out = 0
                offset = 4
                for i in range(min(count, 512)):
                    if offset + row_size > len(buf.raw):
                        break
                    row = _MIB_IFROW.from_buffer_copy(buf.raw[offset:offset + row_size])
                    offset += row_size
                    if row.dwType == _IF_TYPE_SOFTWARE_LOOPBACK:
                        continue
                    if row.dwOperStatus != _IF_OPER_STATUS_UP:
                        continue
                    total_in += int(row.dwInOctets)
                    total_out += int(row.dwOutOctets)
                return total_in, total_out
            except Exception:  # noqa: BLE001
                pass
        if self._psutil is not None:
            try:
                io = self._psutil.net_io_counters()
                if io is not None:
                    return int(io.bytes_recv), int(io.bytes_sent)
            except Exception:  # noqa: BLE001
                pass
        return None

    # ── public API ──────────────────────────────────────────────────────────
    def sample(self) -> Snapshot:
        now = time.monotonic()
        snap = Snapshot(source=self.source)

        # CPU
        cpu_times = self._read_cpu_times()
        if cpu_times is not None:
            elapsed = (now - self._last_time) if self._last_time is not None else 0.0
            if (self._last_cpu is not None and elapsed >= 0.05):
                idle_d = cpu_times[0] - self._last_cpu[0]
                total_d = cpu_times[1] - self._last_cpu[1]
                if total_d > 0:
                    snap.cpu_percent = max(0.0, min(100.0,
                        (1.0 - idle_d / total_d) * 100.0))
            self._last_cpu = cpu_times
        elif self._psutil is not None:
            try:
                snap.cpu_percent = float(self._psutil.cpu_percent(interval=None))
                self.source = "psutil"
            except Exception:  # noqa: BLE001
                snap.cpu_percent = None

        # RAM
        ram_pct, ram_used, ram_total = self._read_ram()
        snap.ram_percent = ram_pct
        snap.ram_used_gb = ram_used
        snap.ram_total_gb = ram_total

        # Network (32-bit counters on the legacy API: handle wraparound)
        net = self._read_net_counters()
        if net is not None:
            if self._last_net is not None and self._last_time is not None:
                dt = now - self._last_time
                if dt >= 0.05:
                    d_in = (net[0] - self._last_net[0]) & 0xFFFFFFFF
                    d_out = (net[1] - self._last_net[1]) & 0xFFFFFFFF
                    snap.net_down_bps = max(0.0, d_in / dt)
                    snap.net_up_bps = max(0.0, d_out / dt)
            self._last_net = net

        self._last_time = now
        snap.source = self.source
        return snap


def format_rate(bps: float | None) -> str:
    if bps is None:
        return "Unavailable"
    value = float(bps)
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if value < 1024 or unit == "GB/s":
            return f"{value:.0f} {unit}" if unit == "B/s" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GB/s"
