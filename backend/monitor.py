"""Background sampling of system resources, network traffic and VPN state."""
import ipaddress
import logging
import platform
import re
import socket
import threading
import time
from collections import deque

import psutil

import winnet
from windevices import DeviceReader
from winproc import AppUsage
from wintemp import TemperatureReader

log = logging.getLogger("uvicorn.error")

SAMPLE_SECONDS = 2
HISTORY_LENGTH = 60
VIEWER_SECONDS = 6  # apps are only listed while somebody is looking
ACTIVITY_LENGTH = 30
# Windows announces network changes; this slow check is only a safety net.
NETWORK_RECHECK_SECONDS = 15
NETWORK_SETTLE_SECONDS = 0.3  # connecting causes a burst of changes

# Friendly names for known VPN clients, matched on the adapter name and
# description. A VPN that is not listed is still detected (see is_vpn) and is
# shown under its adapter description.
VPN_NAMES = [
    (r"sophos", "Sophos Connect"),
    (r"\bP81_|perimeter ?81|harmony", "Harmony SASE (Perimeter 81)"),
    (r"check ?point", "Check Point VPN"),
    (r"anyconnect|cisco secure client", "Cisco Secure Client"),
    (r"fortinet|fortissl", "FortiClient"),
    (r"globalprotect|pangp", "GlobalProtect"),
    (r"juniper|pulse secure|ivanti", "Ivanti Secure Access"),
    (r"sonicwall", "SonicWall"),
    (r"zscaler", "Zscaler"),
    (r"cloudflare", "Cloudflare WARP"),
    (r"tailscale", "Tailscale"),
    (r"zerotier", "ZeroTier"),
    (r"nordlynx|nordvpn", "NordVPN"),
    (r"expressvpn", "ExpressVPN"),
    (r"proton", "Proton VPN"),
    (r"surfshark", "Surfshark"),
    (r"mullvad", "Mullvad VPN"),
    (r"windscribe", "Windscribe"),
    (r"cyberghost", "CyberGhost"),
    (r"private internet access|\bpia\b", "Private Internet Access"),
    (r"hamachi", "LogMeIn Hamachi"),
    (r"\bf5\b", "F5 BIG-IP"),
    (r"citrix", "Citrix Secure Access"),
    (r"netskope", "Netskope"),
    (r"twingate", "Twingate"),
    (r"netbird", "NetBird"),
    (r"watchguard", "WatchGuard"),
    (r"barracuda", "Barracuda VPN"),
    (r"softether|vpn client adapter", "SoftEther VPN"),
]

# Drivers shared by many VPNs. Their description does not say which VPN it is,
# so the connection name is shown too, unless Windows made that name up.
VPN_DRIVERS = [
    (r"wireguard|wintun", "WireGuard"),
    (r"openvpn|tap-windows|\btap\b", "OpenVPN"),
]
DEFAULT_NAME = re.compile(r"(ethernet|local area connection)[*\s\d]*", re.IGNORECASE)
VPN_WORDS = re.compile(r"vpn|tunnel|wintun|wireguard|\btap\b|ipsec", re.IGNORECASE)

# Virtual adapters that are not VPNs.
NOT_VPN = re.compile(
    r"hyper-v|vmware|virtualbox|docker|loopback|wan miniport|bluetooth|wi-fi direct"
    r"|hosted network|teredo|6to4|isatap|ip-https|kernel debug|npcap|usbpcap",
    re.IGNORECASE,
)


def vpn_name(adapter: dict) -> str | None:
    text = f'{adapter["name"]} {adapter["description"]}'
    return next((name for pattern, name in VPN_NAMES if re.search(pattern, text, re.IGNORECASE)), None)


def display_name(adapter: dict) -> str:
    client = vpn_name(adapter)
    if client:
        return client
    if adapter["ppp"]:  # a VPN from Windows Settings, named by the user
        return adapter["name"]
    for pattern, driver in VPN_DRIVERS:
        if re.search(pattern, adapter["description"], re.IGNORECASE):
            return driver if DEFAULT_NAME.fullmatch(adapter["name"]) else f'{adapter["name"]} ({driver})'
    return adapter["description"] or adapter["name"]


def is_vpn(adapter: dict) -> bool:
    """Any virtual adapter counts unless known otherwise, so new VPNs just work.

    Some clients mark their adapter as hardware; those are found by their wording.
    """
    if NOT_VPN.search(adapter["description"]):
        return False
    return not adapter["physical"] or adapter["ppp"] or bool(
        vpn_name(adapter) or VPN_WORDS.search(adapter["description"]))


def has_address(addresses: list) -> bool:
    """True if there is a real IP address, not just a self-assigned one."""
    return any(
        a.family in (socket.AF_INET, socket.AF_INET6)
        and not ipaddress.ip_address(a.address.split("%")[0]).is_link_local
        for a in addresses
    )


class VpnTracker:
    """Remembers VPNs, so that one which disconnects is shown as such."""

    def __init__(self):
        self._known = {}
        self._first = True

    def update(self, adapters: list[dict], connected: set[int]) -> list[dict]:
        found = {}
        for a in adapters:
            client = vpn_name(a)
            up = a["index"] in connected
            # Adapters of unknown clients only count once they have connected.
            if not up and not (client and is_vpn(a)):
                continue
            key = client or a["name"]
            if up or key not in found:
                found[key] = {"name": display_name(a), "adapter": a["name"], "connected": up}
        # Some clients remove their adapter when they disconnect.
        for key, old in self._known.items():
            found.setdefault(key, {**old, "connected": False})
        for key, vpn in found.items():
            old = self._known.get(key)
            if old and old["connected"] == vpn["connected"]:
                vpn["since"] = old["since"]
            else:  # unknown for states that predate the app
                vpn["since"] = None if self._first or (not old and not vpn["connected"]) else time.time()
        self._known, self._first = found, False
        return sorted(({"id": key, **vpn} for key, vpn in found.items()),
                      key=lambda vpn: (not vpn["connected"], vpn["name"]))


def read_network(tracker: VpnTracker) -> dict:
    """VPN status, plus the indexes of the physical adapters."""
    adapters = winnet.list_adapters()
    addresses = psutil.net_if_addrs()
    route_index = winnet.internet_adapter_index()
    connected = {a["index"] for a in adapters
                 if a["up"] and is_vpn(a) and has_address(addresses.get(a["name"], []))}
    return {
        "vpn": {
            "connections": tracker.update(adapters, connected),
            "internet_via": next(
                (display_name(a) if a["index"] in connected else a["name"]
                 for a in adapters if a["index"] == route_index), None),
            "routes_internet": route_index in connected,
        },
        "wifi_connected": any(a["up"] and a["physical"] and a["wifi"] for a in adapters),
        "physical": [a["index"] for a in adapters
                     if a["up"] and a["physical"] and a["index"] not in connected],
    }


def network_changes(old: dict, new: dict) -> list[dict]:
    """Describe what changed between two VPN states, for the activity list."""
    before = {c["id"]: c["connected"] for c in old["connections"]}
    changes = [
        {"text": f'{c["name"]} {"connected" if c["connected"] else "disconnected"}', "good": c["connected"]}
        for c in new["connections"]
        if c["connected"] != before.get(c["id"], False)
    ]
    via = new["internet_via"]
    if via != old["internet_via"]:
        changes.append({"text": f"Internet traffic now goes over {via}" if via else "Internet connection lost",
                        "good": via is not None})
    return [{"time": time.time(), **change} for change in changes]


def read_disks() -> list[dict]:
    disks = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:  # e.g. a locked BitLocker drive
            continue
        disks.append({"name": part.device.rstrip("\\"), "percent": usage.percent,
                      "used": usage.used, "total": usage.total})
    return disks


class Monitor:
    def __init__(self):
        self._stop = threading.Event()
        self._network_changed = threading.Event()
        self._history = deque(maxlen=HISTORY_LENGTH)
        self._network = None  # None until the first successful check
        self._activity = deque(maxlen=ACTIVITY_LENGTH)
        self._apps = None
        self._devices = None
        self._device_reader = None  # belongs to the sampling thread
        self._device_error_logged = False
        self._last_viewed = float("-inf")

    def start(self):
        self._watcher = winnet.ChangeWatcher(self._network_changed.set)
        for loop in (self._sample_loop, self._network_loop):
            threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._stop.set()
        self._network_changed.set()
        self._watcher.close()

    def _network_loop(self):
        tracker, previous = VpnTracker(), None
        while not self._stop.is_set():
            self._network_changed.clear()
            try:
                self._network = read_network(tracker)
                vpn = self._network["vpn"]
                if previous:
                    self._activity.extend(network_changes(previous, vpn))
                previous = vpn
            except Exception:
                log.exception("Could not read VPN status")
                self._network = None
            if self._network_changed.wait(NETWORK_RECHECK_SECONDS):
                self._stop.wait(NETWORK_SETTLE_SECONDS)

    def _read_traffic(self) -> dict:
        # Only physical adapters: VPN traffic also crosses them, so adding the
        # tunnel as well would count it twice.
        network = self._network
        readings = {i: winnet.traffic_bytes(i) for i in (network["physical"] if network else [])}
        return {index: reading for index, reading in readings.items() if reading}

    def _read_devices(self):
        try:
            self._device_reader = self._device_reader or DeviceReader()
            self._devices = self._device_reader.read()
        except OSError as exc:
            if self._devices or not self._device_error_logged:
                log.warning("Could not read device status: %s", exc)
                self._device_error_logged = True
            self._devices = None

    def _sample_loop(self):
        temperature, app_usage = TemperatureReader(), AppUsage()
        psutil.cpu_percent()  # the first call in a thread only sets its baseline
        last, last_time = {}, time.monotonic()
        while not self._stop.wait(SAMPLE_SECONDS):
            try:
                now, now_time = self._read_traffic(), time.monotonic()
                both = now.keys() & last.keys()
                received = sum(max(0, now[i][0] - last[i][0]) for i in both)
                sent = sum(max(0, now[i][1] - last[i][1]) for i in both)
                elapsed = now_time - last_time
                last, last_time = now, now_time
                self._history.append({
                    "time": round(time.time(), 1),
                    "cpu": psutil.cpu_percent(),
                    "memory": psutil.virtual_memory().percent,
                    "temperature": temperature.hottest(),
                    "down_mbps": round(received * 8 / elapsed / 1e6, 2),
                    "up_mbps": round(sent * 8 / elapsed / 1e6, 2),
                })
                if time.monotonic() - self._last_viewed < VIEWER_SECONDS:
                    self._apps = app_usage.top() or self._apps
                    self._read_devices()
            except Exception:
                log.exception("Could not sample resources")

    def snapshot(self) -> dict:
        self._last_viewed = time.monotonic()
        memory = psutil.virtual_memory()
        battery = psutil.sensors_battery()
        network = self._network
        return {
            "hostname": platform.node(),
            "uptime_seconds": int(time.time() - psutil.boot_time()),
            "cpu_cores": psutil.cpu_count(),
            "memory": {"percent": memory.percent, "used": memory.total - memory.available,
                       "total": memory.total},
            "disks": read_disks(),
            "battery": battery and {"percent": battery.percent, "charging": battery.power_plugged},
            "vpn": network and network["vpn"],
            "activity": list(self._activity)[::-1],
            "apps": self._apps,
            "devices": self._devices,
            "wifi_connected": bool(network and network["wifi_connected"]),
            "history": list(self._history),
        }
