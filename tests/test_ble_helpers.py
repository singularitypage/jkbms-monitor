"""Small BLE-helper tests (UUIDs, candidate selection, redaction)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jkbms_monitor.ble_service import (  # noqa: E402
    _adv_device_dict, friendly_ble_error, looks_like_jk_bms, redacted_frame_hex, short_uuid,
)


class BleHelperTest(unittest.TestCase):
    def test_short_uuid_for_bluetooth_base(self):
        self.assertEqual(short_uuid("0000ffe0-0000-1000-8000-00805f9b34fb"), "ffe0")
        self.assertEqual(short_uuid("0000FFE1-0000-1000-8000-00805f9b34fb"), "ffe1")
        self.assertEqual(short_uuid("0xFFE1"), "ffe1")
        self.assertEqual(short_uuid("ffe2"), "ffe2")
        self.assertNotEqual(short_uuid("04100042-727a-0000-0202-00427dfeff02"), "ffe1")

    def test_candidate_detection_from_service_uuid(self):
        self.assertTrue(looks_like_jk_bms("Chrnet60v50ah", ["0000ffe0-0000-1000-8000-00805f9b34fb"]))
        self.assertTrue(looks_like_jk_bms("JK-BD6A24S15P", []))
        self.assertTrue(looks_like_jk_bms("JK_MyBattery", []))
        self.assertFalse(looks_like_jk_bms("HOCO EQ2", ["0000ff00-0000-1000-8000-00805f9b34fb"]))
        self.assertFalse(looks_like_jk_bms("", []))

    def test_adv_dict_handles_bleak_discover_return_adv_shape(self):
        dev = SimpleNamespace(name=None, address="AA:BB:CC:DD:EE:FF")
        adv = SimpleNamespace(local_name="Chrnet60v50ah", rssi=-61,
                              service_uuids=["0000ffe0-0000-1000-8000-00805f9b34fb"])
        row = _adv_device_dict(dev.address, (dev, adv))
        self.assertEqual(row["name"], "Chrnet60v50ah")
        self.assertEqual(row["rssi"], -61)
        self.assertTrue(row["candidate"])
        self.assertEqual(row["address"], dev.address)

    def test_adv_dict_handles_missing_fields(self):
        dev = SimpleNamespace(name="", address="11:22:33:44:55:66")
        row = _adv_device_dict(dev.address, (dev, None))
        self.assertEqual(row["name"], "Без имени")
        self.assertEqual(row["rssi"], -127)
        self.assertFalse(row["candidate"])

    def test_friendly_errors_do_not_leak_stack_traces(self):
        self.assertIn("доступ", friendly_ble_error(RuntimeError("Access is denied. (0x80070005)")))
        self.assertIn("время ожидания", friendly_ble_error(RuntimeError("Timed out")))
        self.assertIn("не найдено", friendly_ble_error(RuntimeError("Device not found")))
        self.assertIn("FFE", friendly_ble_error(RuntimeError("GATT protocol error")))
        self.assertEqual(friendly_ble_error(RuntimeError("plain failure")), "plain failure")

    def test_device_info_hex_is_redacted_without_modifying_input(self):
        frame = bytearray(300)
        frame[:4] = bytes((0x55, 0xAA, 0xEB, 0x90))
        frame[4] = 0x03
        for i in range(100, 160):
            frame[i] = i % 256
        original = bytes(frame)
        text = redacted_frame_hex(bytes(frame))
        out = bytes.fromhex(text)
        self.assertEqual(len(out), 300)
        for start, end in ((62, 78), (102, 118), (118, 134), (134, 150)):
            self.assertTrue(all(b == 0 for b in out[start:end]))
        self.assertEqual(bytes(frame), original)


if __name__ == "__main__":
    unittest.main()
