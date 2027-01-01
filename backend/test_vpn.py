"""VPN detection, checked against the adapter descriptions different clients use."""
import unittest

from monitor import VpnTracker, display_name, is_vpn

VPNS = [  # connection name, adapter description, name shown
    ("Ethernet 2", "Sophos TAP Adapter", "Sophos Connect"),
    ("P81_Office_WG", "WireGuard Tunnel", "Harmony SASE (Perimeter 81)"),
    ("Ethernet 3", "Cisco AnyConnect Virtual Miniport Adapter for Windows x64", "Cisco Secure Client"),
    ("Ethernet 3", "Fortinet SSL VPN Virtual Ethernet Adapter", "FortiClient"),
    ("Ethernet 3", "PANGP Virtual Ethernet Adapter Secure", "GlobalProtect"),
    ("Ethernet 3", "Juniper Networks Virtual Adapter", "Ivanti Secure Access"),
    ("Ethernet 3", "Check Point Virtual Network Adapter For Endpoint VPN Client", "Check Point VPN"),
    ("Ethernet 3", "Zscaler Network Adapter 1.0.2.0", "Zscaler"),
    ("CloudflareWARP", "Cloudflare WARP Interface Tunnel", "Cloudflare WARP"),
    ("Tailscale", "Tailscale Tunnel", "Tailscale"),
    ("ZeroTier One", "ZeroTier Virtual Port", "ZeroTier"),
    ("NordLynx", "NordLynx Tunnel", "NordVPN"),
    ("Ethernet 3", "TAP-NordVPN Windows Adapter V9", "NordVPN"),
    ("Ethernet 3", "ExpressVPN TAP Adapter", "ExpressVPN"),
    ("ProtonVPN", "ProtonVPN Tunnel", "Proton VPN"),
    ("Mullvad", "Mullvad Tunnel", "Mullvad VPN"),
    ("Ethernet 3", "F5 Networks VPN Adapter", "F5 BIG-IP"),
    ("Hamachi", "LogMeIn Hamachi Virtual Ethernet Adapter", "LogMeIn Hamachi"),
    ("home-vpn", "WireGuard Tunnel", "home-vpn (WireGuard)"),
    ("Local Area Connection", "TAP-Windows Adapter V9", "OpenVPN"),
    ("Ethernet 3", "A Brand New Secure Adapter", "A Brand New Secure Adapter"),
]

NOT_VPNS = [  # description, physical
    ("Intel(R) Wi-Fi 6 AX201 160MHz", True),
    ("Intel(R) Ethernet Connection (10) I219-V", True),
    ("Realtek PCIe GbE Family Controller", True),
    ("Remote NDIS based Internet Sharing Device", True),
    ("Hyper-V Virtual Ethernet Adapter #2", False),
    ("VMware Virtual Ethernet Adapter for VMnet8", False),
    ("VirtualBox Host-Only Ethernet Adapter", False),
    ("Software Loopback Interface 1", False),
    ("Microsoft Wi-Fi Direct Virtual Adapter", False),
    ("Bluetooth Device (Personal Area Network)", False),
    ("WAN Miniport (IKEv2)", False),
    ("Npcap Loopback Adapter", False),
]


def adapter(name, description, index=1, physical=False, ppp=False, up=True):
    return {"index": index, "name": name, "description": description, "physical": physical, "ppp": ppp, "up": up}


class VpnDetection(unittest.TestCase):
    def test_vpns_are_detected_and_named(self):
        for name, description, shown in VPNS:
            with self.subTest(description):
                self.assertTrue(is_vpn(adapter(name, description)))
                self.assertEqual(display_name(adapter(name, description)), shown)

    def test_vpn_marked_as_hardware(self):
        self.assertTrue(is_vpn(adapter("Ethernet 3", "Acme VPN Adapter", physical=True)))

    def test_windows_settings_vpn_uses_its_own_name(self):
        office = adapter("Office", "Office", ppp=True)
        self.assertTrue(is_vpn(office))
        self.assertEqual(display_name(office), "Office")

    def test_other_adapters_are_not_vpns(self):
        for description, physical in NOT_VPNS:
            with self.subTest(description):
                self.assertFalse(is_vpn(adapter("Ethernet", description, physical=physical)))

    def test_many_at_once_and_disconnecting(self):
        adapters = [adapter(f"{name} {i}", description, index=i) for i, (name, description) in enumerate(
            [("work", "WireGuard Tunnel"), ("home", "WireGuard Tunnel"), ("x", "Brand New Adapter")])]
        tracker = VpnTracker()
        self.assertEqual([v["connected"] for v in tracker.update(adapters, {0, 1, 2})], [True] * 3)
        # One goes down and another removes its adapter: both stay listed.
        after = {v["adapter"]: v["connected"] for v in tracker.update(
            [adapters[0], {**adapters[1], "up": False}], {0})}
        self.assertEqual(after, {"work 0": True, "home 1": False, "x 2": False})


if __name__ == "__main__":
    unittest.main()
