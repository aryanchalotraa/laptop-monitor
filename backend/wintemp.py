"""Temperature from the Windows "Thermal Zone Information" performance counter.

This is the one temperature source Windows offers without administrator rights.
It reports the zones the laptop's firmware defines, usually the processor area,
rather than individual CPU cores. Some computers do not provide any.
"""
import ctypes
from ctypes import wintypes

COUNTER = r"\Thermal Zone Information(*)\High Precision Temperature"  # tenths of a kelvin
PDH_FMT_DOUBLE = 0x00000200
PDH_MORE_DATA = 0x800007D2
VALID_STATUSES = (0, 1)  # PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA


class _Value(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("formatted", _Value)]


_pdh = ctypes.WinDLL("pdh")
_pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
_pdh.PdhAddEnglishCounterW.argtypes = [
    wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
_pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
_pdh.PdhGetFormattedCounterArrayW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
for _function in (_pdh.PdhOpenQueryW, _pdh.PdhAddEnglishCounterW,
                  _pdh.PdhCollectQueryData, _pdh.PdhGetFormattedCounterArrayW):
    _function.restype = wintypes.DWORD


class TemperatureReader:
    def __init__(self):
        self._query, self._counter = wintypes.HANDLE(), wintypes.HANDLE()
        self._available = (
            _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) == 0
            and _pdh.PdhAddEnglishCounterW(self._query, COUNTER, 0, ctypes.byref(self._counter)) == 0
        )

    def zones(self) -> dict[str, float]:
        """Temperature in Celsius of each thermal zone."""
        if not self._available or _pdh.PdhCollectQueryData(self._query):
            return {}
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        args = (self._counter, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count))
        if _pdh.PdhGetFormattedCounterArrayW(*args, None) != PDH_MORE_DATA:
            return {}
        buffer = ctypes.create_string_buffer(size.value)
        if _pdh.PdhGetFormattedCounterArrayW(*args, buffer):
            return {}
        items = ctypes.cast(buffer, ctypes.POINTER(_Item))
        return {
            items[i].name: items[i].formatted.value / 10 - 273.15
            for i in range(count.value)
            if items[i].formatted.status in VALID_STATUSES
        }

    def hottest(self) -> float | None:
        # Zones without a working sensor report values such as 0 K.
        plausible = [celsius for celsius in self.zones().values() if 0 < celsius < 125]
        return round(max(plausible), 1) if plausible else None
