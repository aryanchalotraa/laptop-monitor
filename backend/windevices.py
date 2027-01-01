"""Whether WiFi, Bluetooth, the microphone and the speakers are on.

Calls the Windows COM and WinRT interfaces directly through ctypes, so no extra
packages are needed. Everything here only reads; nothing is switched or recorded.
"""
import ctypes
import time
import uuid
import winreg
from contextlib import contextmanager
from ctypes import wintypes

CLSCTX_ALL = 23
RO_INIT_MULTITHREADED = 1
ERROR_NOT_FOUND = -2147023728  # 0x80070490, there is no such audio device
VT_LPWSTR = 31
RENDER, CAPTURE = 0, 1  # speakers, microphone
RADIO_STATES = {1: "on", 2: "off", 3: "disabled"}
RADIO_KINDS = {1: "wifi", 3: "bluetooth"}
ASYNC_STARTED, ASYNC_COMPLETED = 0, 1
MICROPHONE_KEY = (r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager"
                  r"\ConsentStore\microphone")


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class PropertyKey(ctypes.Structure):
    _fields_ = [("format", GUID), ("id", wintypes.DWORD)]


class PropVariant(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                ("text", ctypes.c_wchar_p), ("padding", ctypes.c_void_p)]


CLSID_DEVICE_ENUMERATOR = GUID("bcde0395-e52f-467c-8e3d-c4579291692e")
IID_DEVICE_ENUMERATOR = GUID("a95664d2-9614-4f35-a746-de8db63617e6")
IID_ENDPOINT_VOLUME = GUID("5cdf2c82-841e-4546-9722-0cf74078229a")
IID_RADIO_STATICS = GUID("5fb6a12e-67cb-46ae-aae9-65919f86eff4")
IID_ASYNC_INFO = GUID("00000036-0000-0000-c000-000000000046")
FRIENDLY_NAME = PropertyKey(GUID("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)

_ole32 = ctypes.OleDLL("ole32")
_combase = ctypes.OleDLL("combase")
_combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
_combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
_combase.RoGetActivationFactory.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]


def _call(pointer, method, *args):
    """Call a COM method by its position in the interface. Raises OSError on failure."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *(type(a) for a in args))
    prototype(table[method])(pointer, *args)


def _pointer(value):
    return ctypes.cast(ctypes.byref(value), ctypes.c_void_p)


@contextmanager
def _interface(pointer, method, *args):
    """Call a method whose last argument returns an interface, and release it afterwards."""
    result = ctypes.c_void_p()
    _call(pointer, method, *args, _pointer(result))
    try:
        yield result
    finally:
        _release(result)


def _release(pointer):
    if pointer:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])(pointer)


def _microphone_access() -> tuple[bool, list[str]]:
    """Whether Windows privacy settings allow the microphone, and the apps using it now."""
    allowed, apps = True, []

    def scan(path):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                name = winreg.EnumKey(key, i)
                if name == "NonPackaged":
                    scan(rf"{path}\{name}")
                    continue
                with winreg.OpenKey(key, name) as app:
                    try:
                        started = winreg.QueryValueEx(app, "LastUsedTimeStart")[0]
                        stopped = winreg.QueryValueEx(app, "LastUsedTimeStop")[0]
                    except OSError:
                        continue
                if started and not stopped:
                    # Desktop apps are stored as a path, store apps as Publisher.App_id
                    apps.append(name.split("#")[-1].removesuffix(".exe") if "#" in name
                                else name.split("_")[0].split(".")[-1])

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MICROPHONE_KEY) as key:
            allowed = winreg.QueryValueEx(key, "Value")[0] != "Deny"
        scan(MICROPHONE_KEY)
    except OSError:
        pass
    return allowed, sorted(set(apps))


class DeviceReader:
    """Create and use it in one thread."""

    def __init__(self):
        _combase.RoInitialize(RO_INIT_MULTITHREADED)
        self._enumerator = ctypes.c_void_p()
        _ole32.CoCreateInstance(ctypes.byref(CLSID_DEVICE_ENUMERATOR), None, CLSCTX_ALL,
                                ctypes.byref(IID_DEVICE_ENUMERATOR), ctypes.byref(self._enumerator))

    def _audio(self, direction) -> dict:
        try:
            with _interface(self._enumerator, 4, ctypes.c_int(direction), ctypes.c_int(0)) as device:
                muted, volume, name = wintypes.BOOL(), ctypes.c_float(), PropVariant()
                with _interface(device, 3, _pointer(IID_ENDPOINT_VOLUME), wintypes.DWORD(CLSCTX_ALL),
                                ctypes.c_void_p()) as endpoint:
                    _call(endpoint, 9, _pointer(volume))
                    _call(endpoint, 15, _pointer(muted))
                with _interface(device, 4, wintypes.DWORD(0)) as properties:
                    _call(properties, 5, _pointer(FRIENDLY_NAME), _pointer(name))
                label = name.text if name.type == VT_LPWSTR else None
                _ole32.PropVariantClear(ctypes.byref(name))
        except OSError as exc:
            if exc.winerror == ERROR_NOT_FOUND:
                return {"state": "missing"}
            raise
        return {"state": "muted" if muted.value else "on", "volume": round(volume.value * 100), "name": label}

    def _radios(self) -> dict:
        found = {}
        class_name, factory = ctypes.c_void_p(), ctypes.c_void_p()
        text = "Windows.Devices.Radios.Radio"
        _combase.WindowsCreateString(text, len(text), ctypes.byref(class_name))
        try:
            _combase.RoGetActivationFactory(class_name, ctypes.byref(IID_RADIO_STATICS), ctypes.byref(factory))
        finally:
            _combase.WindowsDeleteString(class_name)
        try:
            with (_interface(factory, 6) as operation,
                  _interface(operation, 0, _pointer(IID_ASYNC_INFO)) as info):
                status, deadline = ctypes.c_int(ASYNC_STARTED), time.monotonic() + 2
                while status.value == ASYNC_STARTED and time.monotonic() < deadline:
                    time.sleep(0.005)
                    _call(info, 7, _pointer(status))
                if status.value != ASYNC_COMPLETED:
                    raise OSError("Windows did not list the radios")
                with _interface(operation, 8) as radios:
                    count = ctypes.c_uint32()
                    _call(radios, 7, _pointer(count))
                    for i in range(count.value):
                        with _interface(radios, 6, ctypes.c_uint32(i)) as radio:
                            state, kind = ctypes.c_int(), ctypes.c_int()
                            _call(radio, 9, _pointer(state))
                            _call(radio, 11, _pointer(kind))
                        name = RADIO_KINDS.get(kind.value)
                        # With several adapters of one kind, one that is on wins.
                        if name and found.get(name) != "on":
                            found[name] = RADIO_STATES.get(state.value, "unknown")
                _call(info, 10)  # Close
        finally:
            _release(factory)
        return {name: {"state": found.get(name, "missing")} for name in RADIO_KINDS.values()}

    def read(self) -> dict:
        microphone = self._audio(CAPTURE)
        allowed, apps = _microphone_access()
        microphone["used_by"] = apps
        if not allowed and microphone["state"] != "missing":
            microphone["state"] = "blocked"
        return {**self._radios(), "microphone": microphone, "speakers": self._audio(RENDER)}
