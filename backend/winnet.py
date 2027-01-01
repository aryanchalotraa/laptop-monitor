"""Network adapter details from the Windows IP Helper API.

Called directly because starting PowerShell for the same information costs
seconds of CPU time, which would show up in the usage this app reports.
"""
import ctypes
import logging
import socket
import struct
from ctypes import wintypes

log = logging.getLogger("uvicorn.error")

IF_TYPE_PPP = 23  # VPNs set up in Windows Settings
IF_TYPE_WIFI = 71
OPER_STATUS_UP = 1
FLAG_HARDWARE = 0x01
FLAG_FILTER = 0x02
IN_OCTETS, OUT_OCTETS = 0, 9  # positions in MIB_IF_ROW2.Counters


class MIB_IF_ROW2(ctypes.Structure):
    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64),
        ("InterfaceIndex", wintypes.ULONG),
        ("InterfaceGuid", ctypes.c_byte * 16),
        ("Alias", ctypes.c_wchar * 257),
        ("Description", ctypes.c_wchar * 257),
        ("PhysicalAddressLength", wintypes.ULONG),
        ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", wintypes.ULONG),
        ("Type", wintypes.ULONG),
        ("TunnelType", ctypes.c_int),
        ("MediaType", ctypes.c_int),
        ("PhysicalMediumType", ctypes.c_int),
        ("AccessType", ctypes.c_int),
        ("DirectionType", ctypes.c_int),
        ("Flags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_int),
        ("AdminStatus", ctypes.c_int),
        ("MediaConnectState", ctypes.c_int),
        ("NetworkGuid", ctypes.c_byte * 16),
        ("ConnectionType", ctypes.c_int),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("Counters", ctypes.c_uint64 * 18),
    ]


class MIB_IF_TABLE2(ctypes.Structure):
    _fields_ = [("NumEntries", wintypes.ULONG), ("Table", MIB_IF_ROW2 * 1)]


_iphlpapi = ctypes.WinDLL("iphlpapi")
_iphlpapi.GetIfTable2.argtypes = [ctypes.POINTER(ctypes.POINTER(MIB_IF_TABLE2))]
_iphlpapi.FreeMibTable.argtypes = [ctypes.c_void_p]
_iphlpapi.FreeMibTable.restype = None
_iphlpapi.GetIfEntry2.argtypes = [ctypes.POINTER(MIB_IF_ROW2)]
_iphlpapi.GetBestInterface.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]


def list_adapters() -> list[dict]:
    table = ctypes.POINTER(MIB_IF_TABLE2)()
    error = _iphlpapi.GetIfTable2(ctypes.byref(table))
    if error:
        raise ctypes.WinError(error)
    try:
        rows = ctypes.cast(table.contents.Table, ctypes.POINTER(MIB_IF_ROW2))
        return [
            {"index": row.InterfaceIndex, "name": row.Alias, "description": row.Description,
             "up": row.OperStatus == OPER_STATUS_UP, "ppp": row.Type == IF_TYPE_PPP,
             "wifi": row.Type == IF_TYPE_WIFI, "physical": bool(row.Flags & FLAG_HARDWARE)}
            for row in (rows[i] for i in range(table.contents.NumEntries))
            if not row.Flags & FLAG_FILTER
        ]
    finally:
        _iphlpapi.FreeMibTable(table)


def internet_adapter_index() -> int | None:
    """Adapter Windows would use for a public address. Looks up the route, sends nothing."""
    address = struct.unpack("=I", socket.inet_aton("1.1.1.1"))[0]
    index = wintypes.DWORD()
    error = _iphlpapi.GetBestInterface(address, ctypes.byref(index))
    return None if error else index.value


def traffic_bytes(index: int) -> tuple[int, int] | None:
    """Total bytes received and sent by one adapter."""
    row = MIB_IF_ROW2(InterfaceIndex=index)
    if _iphlpapi.GetIfEntry2(ctypes.byref(row)):
        return None
    return row.Counters[IN_OCTETS], row.Counters[OUT_OCTETS]


_ChangeCallback = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)


class ChangeWatcher:
    """Calls on_change, from a Windows thread, when an adapter, address or route changes."""

    def __init__(self, on_change):
        # Keep a reference: Windows calls this for as long as it is registered.
        self._callback = _ChangeCallback(lambda context, row, kind: on_change())
        self._handles = []
        for name in ("NotifyIpInterfaceChange", "NotifyUnicastIpAddressChange", "NotifyRouteChange2"):
            register = getattr(_iphlpapi, name)
            register.argtypes = [ctypes.c_ushort, _ChangeCallback, ctypes.c_void_p,
                                 ctypes.c_ubyte, ctypes.POINTER(wintypes.HANDLE)]
            handle = wintypes.HANDLE()
            error = register(0, self._callback, None, False, ctypes.byref(handle))
            if error:
                log.warning("%s failed with error %s", name, error)
            else:
                self._handles.append(handle)

    def close(self):
        for handle in self._handles:
            _iphlpapi.CancelMibChangeNotify2(handle)
        self._handles.clear()
