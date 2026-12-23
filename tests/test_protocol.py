"""Protocol, frame assembly, and safety tests (stdlib unittest)."""
from __future__ import annotations

import json
import random
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jkbms_monitor import protocol as p  # noqa: E402

FIXTURES = json.loads((ROOT / "tests" / "fixtures" / "upstream_frames.json").read_text(encoding="utf-8"))["frames"]
FX = {f["name"]: bytes.fromhex(f["hex"]) for f in FIXTURES if f["hex"]}


def seal(frame: bytearray) -> bytes:
    frame[299] = sum(frame[:299]) & 0xFF
    return bytes(frame)


def put16(buf: bytearray, off: int, value: int) -> None:
    buf[off:off + 2] = int(value).to_bytes(2, "little", signed=value < 0)


def put32(buf: bytearray, off: int, value: int) -> None:
    buf[off:off + 4] = int(value).to_bytes(4, "little", signed=value < 0)


def make_cell_32s(*, current: float = -12.4, n_cells: int = 17, error_mask: int = 0,
                  wire_mask: int = 0, balancing_action: int = 0) -> bytes:
    d = bytearray(300)
    d[:4] = p.RESPONSE_PREAMBLE
    d[4] = 0x02
    d[5] = 0x2A
    voltages = [3.701 + (i % 5) * 0.004 for i in range(n_cells)]
    for i, voltage in enumerate(voltages):
        put16(d, 6 + 2 * i, int(round(voltage * 1000)))
        put16(d, 80 + 2 * i, 300 + i * 3)
    put32(d, 70, (1 << n_cells) - 1)
    put16(d, 144, 291)             # MOSFET temperature 29.1 C
    put32(d, 146, wire_mask)
    pack = round(sum(voltages), 3)
    put32(d, 150, int(round(pack * 1000)))
    put32(d, 158, int(round(current * 1000)))  # signed current
    put16(d, 162, 250)
    put16(d, 164, -2000)           # unknown sentinel
    put32(d, 166, error_mask)
    put16(d, 170, -420)            # balancing current -0.420 A
    d[172] = balancing_action
    d[173] = 64
    put32(d, 174, 19738)           # 19.738 Ah remaining at 64 %
    put32(d, 178, 30841)           # BMS estimate of full-charge capacity: 30.841 Ah
    put32(d, 182, 184)
    put32(d, 186, 7284400)
    d[190] = 96
    d[191] = 0
    put32(d, 194, 1473120)
    d[198] = 1
    d[199] = 1
    d[214] = 0x0F
    d[215] = 0
    put16(d, 218, 0)
    d[245] = 0
    put16(d, 254, 284)             # sensor 5 mirrors MOSFET on this hardware
    put16(d, 256, -2000)           # sensor 4 not fitted
    put16(d, 258, 268)             # sensor 3
    put32(d, 266, 2174)            # Details log count
    put32(d, 270, 86400)           # Sleep timer, seconds
    d[275] = 1                     # NCM/NCA
    d[280] = 0                     # Bulk
    d[281] = 1                     # LCD alarm active (bit 0)
    return seal(d)


def make_settings_32s() -> bytes:
    d = bytearray(300)
    d[:4] = p.RESPONSE_PREAMBLE
    d[4] = 0x01
    d[5] = 7
    for off, val in ((10, 3000), (14, 3200), (18, 4200), (22, 4050), (26, 15),
                     (34, 3000), (38, 4100), (42, 4000), (46, 2800), (50, 40000),
                     (62, 60000), (78, 600), (130, 40000)):
        put32(d, off, val)
    put32(d, 30, 4150)
    for off, val in ((54, 10), (58, 60), (66, 20), (70, 60), (74, 30),
                     (82, 550), (86, 500), (90, 650), (94, 550),
                     (98, -50), (102, 0), (106, 850), (110, 700),
                     (134, 300), (138, 3900)):
        put32(d, off, val)
    d[114] = 16
    d[118] = 1
    d[122] = 1
    d[126] = 0
    for i in range(32):
        put32(d, 142 + 4 * i, 100 + i)  # 32S-only wire resistance layout
    put32(d, 270, 1)
    put32(d, 274, 2)
    put16(d, 282, 0x0411)             # heating enabled + display always on + bit10
    d[284] = 5
    d[285] = 10
    d[286] = 24
    d[296] = -20 & 0xFF
    d[297] = -15 & 0xFF
    put32(d, 6, 3450)                 # smart sleep voltage
    return seal(d)


class ProtocolFixturesTest(unittest.TestCase):
    def test_request_bytes_are_exact(self):
        self.assertEqual(p.build_device_info_request().hex(), "aa5590eb97000000000000000000000000000011")
        self.assertEqual(p.build_settings_request().hex(), "aa5590eb96000000000000000000000000000010")
        self.assertEqual(len(p.build_device_info_request()), 20)

    def test_write_commands_cannot_be_built(self):
        for cmd in (0x9B, 0x9C, 0x9F, 0xA0, 0xA2, 0x3E, 0x00, 0xFF):
            with self.assertRaises(ValueError):
                p.build_request(cmd)

    def test_software_protocol_selection(self):
        self.assertIs(p.protocol_for_software("20.27"), p.FrameLayout.JK02_32S)
        self.assertIs(p.protocol_for_software("14.20"), p.FrameLayout.JK02_32S)
        self.assertIs(p.protocol_for_software("11.0"), p.FrameLayout.JK02_32S)
        self.assertIs(p.protocol_for_software("10.07"), p.FrameLayout.JK02_24S)
        self.assertIs(p.protocol_for_software("6.1"), p.FrameLayout.JK02_24S)
        self.assertIs(p.protocol_for_software("3.3.0"), p.FrameLayout.JK04)
        self.assertIsNone(p.protocol_for_software("unknown"))
        self.assertIsNone(p.protocol_for_software("0.0"))

    def test_real_24s_cell_frame(self):
        info = p.parse_cell_info(FX["jk02_24s_cell_1"], p.FrameLayout.JK02_24S, received_at=1.0)
        self.assertEqual(info.cells[0].number, 1)
        self.assertEqual(info.cell_count, 16)
        self.assertAlmostEqual(info.pack_voltage, 53.251, places=3)
        self.assertAlmostEqual(info.current, 0.0, places=3)
        self.assertEqual(info.soc, 84)
        self.assertEqual(info.soh, 100)
        self.assertEqual(info.cycle_count, 0)
        self.assertEqual(info.min_cell_voltage, 3.327)
        self.assertEqual(info.max_cell_voltage, 3.329)
        self.assertEqual(info.min_cell_number, 1)  # 0x0CFF = 3327 mV on cell 1
        self.assertEqual(info.max_cell_number, 2)  # first of the tied maximum cells
        self.assertEqual(info.temp_sensors, (19.0, 19.1, None, None, None))
        self.assertEqual(info.mos_temperature, 21.0)
        self.assertEqual(info.error_mask, 0)
        self.assertEqual(info.received_at, 1.0)

    def test_all_six_upstream_24s_frames_decode(self):
        for i in range(1, 7):
            info = p.parse_cell_info(FX[f"jk02_24s_cell_{i}"], p.FrameLayout.JK02_24S)
            self.assertEqual(info.cell_count, 16)
            self.assertEqual(info.layout, p.FrameLayout.JK02_24S)
            self.assertEqual(info.frame_counter, (0x8C, 0x8D, 0x8E, 0x91, 0x92, 0x93)[i - 1])
            self.assertAlmostEqual(info.pack_voltage, 53.25, delta=0.01)

    def test_real_24s_settings_frame(self):
        s = p.parse_settings(FX["jk02_24s_type1_line1579"], p.FrameLayout.JK02_24S)
        self.assertEqual(s.cell_count, 13)
        self.assertAlmostEqual(s.cell_uvp, 2.9)
        self.assertAlmostEqual(s.cell_ovp, 4.3)
        self.assertAlmostEqual(s.max_charge_current, 25.0)
        self.assertAlmostEqual(s.max_discharge_current, 150.0)
        self.assertAlmostEqual(s.nominal_capacity, 5.0)
        self.assertTrue(s.charge_enabled and s.discharge_enabled and s.balancer_enabled)
        self.assertAlmostEqual(s.charge_otp, 70.0)
        self.assertAlmostEqual(s.charge_utp, -20.0)
        self.assertAlmostEqual(s.mos_otp, 90.0)
        self.assertIsNone(s.heating_enabled)
        self.assertIsNone(s.discharge_utp)

    def test_real_device_info_frames_identify_layout(self):
        cases = [
            ("jk02_24s_type3_line2066", "JK-B2A24S15P", "10.XW", "10.07", p.FrameLayout.JK02_24S),
            ("jk02_32s_type3_line2083", "JK_PB2A16S15P", "14.XA", "14.20", p.FrameLayout.JK02_32S),
            ("jk04_type3_line2035", "JK-B2A16S", "3.0", "3.3.0", p.FrameLayout.JK04),
        ]
        for name, model, hw, sw, layout in cases:
            info = p.parse_device_info(FX[name])
            self.assertEqual((info.model, info.hardware_version, info.software_version, info.layout_hint),
                             (model, hw, sw, layout))

    def test_real_jk04_cell_frame_decodes_as_experimental(self):
        info = p.parse_cell_info(FX["jk04_type2_line1392"], p.FrameLayout.JK04)
        self.assertEqual(info.cell_count, 16)
        self.assertAlmostEqual(info.pack_voltage, 53.643, places=2)
        self.assertEqual(info.layout, p.FrameLayout.JK04)
        self.assertEqual(info.soc, 0)       # not present in JK04 cell frame
        self.assertIsNone(info.mos_temperature)

    def test_bad_checksum_or_wrong_type_is_rejected(self):
        bad = bytearray(FX["jk02_24s_cell_1"])
        bad[50] ^= 0x01
        with self.assertRaises(ValueError):
            p.parse_cell_info(bytes(bad), p.FrameLayout.JK02_24S)
        with self.assertRaises(ValueError):
            p.parse_settings(FX["jk02_24s_cell_1"], p.FrameLayout.JK02_24S)


class Synthetic32STest(unittest.TestCase):
    def test_synthetic_32s_cell_info(self):
        frame = make_cell_32s(error_mask=(1 << 4) | (1 << 19), wire_mask=1 << 2, balancing_action=2)
        info = p.parse_cell_info(frame, p.FrameLayout.JK02_32S, received_at=2.0)
        self.assertEqual(info.cell_count, 17)
        self.assertEqual(info.layout, p.FrameLayout.JK02_32S)
        self.assertEqual(info.frame_counter, 0x2A)
        self.assertEqual(info.soc, 64)
        self.assertEqual(info.soh, 96)
        self.assertEqual(info.cycle_count, 184)
        self.assertAlmostEqual(info.pack_voltage, sum(c.voltage for c in info.cells), places=3)
        self.assertAlmostEqual(info.current, -12.4)
        self.assertAlmostEqual(info.power, info.pack_voltage * info.current, places=2)
        self.assertEqual(info.min_cell_number, 1)
        self.assertEqual(info.max_cell_number, 5)
        self.assertAlmostEqual(info.delta_cell_voltage, 0.016, places=3)
        self.assertEqual(info.temp_sensors, (25.0, None, 26.8, None, 28.4))
        self.assertEqual(info.mos_temperature, 29.1)
        self.assertEqual(info.error_mask, (1 << 4) | (1 << 19))
        self.assertEqual(info.balancing_current, -0.42)
        self.assertEqual(info.balancing_action, 2)
        self.assertEqual(info.balancing_label, "разрядный балансир")
        self.assertTrue(info.charge_mos and info.discharge_mos)
        self.assertTrue(info.cells[2].wire_warning)
        self.assertFalse(info.cells[0].wire_warning)
        self.assertEqual(info.charge_status, "Bulk")
        self.assertEqual(info.battery_type, "NCM/NCA")
        self.assertEqual(info.max_cell_voltage, 3.717)
        self.assertAlmostEqual(info.full_charge_capacity, 30.841)
        self.assertAlmostEqual(info.remaining_capacity, 19.738)
        self.assertEqual(info.detail_log_count, 2174)
        self.assertEqual(info.sleep_timer_seconds, 86400)
        self.assertEqual(info.switch_status, 1)
        self.assertTrue(info.lcd_alarm)
        self.assertEqual(info.battery_type_code, 1)
        self.assertEqual(info.charge_status_code, 0)
        self.assertEqual(len(info.cell_voltages), 32)
        self.assertEqual(len(info.cell_resistances), 32)
        self.assertEqual(info.enabled_cell_mask, (1 << 17) - 1)
        # raw slots beyond the 17 active cells are preserved as zeros for the Status grid
        self.assertEqual(info.cell_voltages[17:], (0.0,) * 15)
        self.assertAlmostEqual(info.cell_resistances[0], 0.300)
        self.assertEqual(p.active_error_labels(info.error_mask),
                         ["Батарея полностью заряжена", "Пароль настроек всё ещё стандартный"])

    def test_capacity_setting_and_bms_full_charge_estimate_are_distinct(self):
        # Regression for the v1 bug: do not present the BMS's SOH-dependent
        # estimate (byte 178) as the configured capacity shown by JK's app.
        info = p.parse_cell_info(make_cell_32s(), p.FrameLayout.JK02_32S)
        settings = p.parse_settings(make_settings_32s(), p.FrameLayout.JK02_32S)
        self.assertAlmostEqual(settings.nominal_capacity, 40.0)
        self.assertAlmostEqual(info.full_charge_capacity, 30.841)
        self.assertNotAlmostEqual(settings.nominal_capacity, info.full_charge_capacity)

    def test_synthetic_32s_settings_offsets(self):
        s = p.parse_settings(make_settings_32s(), p.FrameLayout.JK02_32S)
        self.assertEqual(s.layout, p.FrameLayout.JK02_32S)
        self.assertEqual(s.cell_count, 16)
        self.assertAlmostEqual(s.cell_uvp, 3.0)
        self.assertAlmostEqual(s.cell_ovp, 4.2)
        self.assertAlmostEqual(s.soc100_voltage, 4.15)
        self.assertAlmostEqual(s.max_balance_current, 0.6)
        self.assertAlmostEqual(s.nominal_capacity, 40.0)
        self.assertAlmostEqual(s.smart_sleep_voltage, 3.45)
        self.assertAlmostEqual(s.charge_utp, -5.0)
        self.assertAlmostEqual(s.charge_otp, 55.0)
        self.assertEqual(s.charge_ocp_delay, 10)
        self.assertEqual(s.charge_ocp_recovery, 60)
        self.assertEqual(s.short_circuit_delay_us, 300)
        self.assertEqual(s.device_address, 1)
        self.assertEqual(s.precharge_time, 2)
        self.assertTrue(s.heating_enabled)
        self.assertEqual(s.heating_start_temp, 5.0)
        self.assertEqual(s.heating_stop_temp, 10.0)
        self.assertEqual(s.smart_sleep_delay, 24)
        self.assertAlmostEqual(s.discharge_utp, -20.0)
        self.assertAlmostEqual(s.discharge_utp_recovery, -15.0)
        self.assertTrue(s.charge_enabled and s.discharge_enabled and not s.balancer_enabled)

    def test_negative_current_and_unknown_sentinel(self):
        info = p.parse_cell_info(make_cell_32s(current=-0.000), p.FrameLayout.JK02_32S)
        self.assertEqual(info.current, 0.0)
        self.assertEqual(info.temp_sensors[1], None)


class FrameAssemblerTest(unittest.TestCase):
    def setUp(self):
        self.frame = make_cell_32s()
        self.ack = bytes.fromhex("aa5590ebc8010100000000000000000000000044")

    def test_fragmented_stream_with_noise_and_ack(self):
        a = p.FrameAssembler()
        blob = b"AT\r\n" + self.ack + b"hello" + self.frame[:150]
        r = a.feed(blob)
        self.assertEqual(r.frames, [])
        self.assertEqual(r.acknowledgements, [1])
        r = a.feed(self.frame[150:] + b"AT\r\n")
        self.assertEqual(r.frames, [self.frame])
        self.assertEqual(a.frames_ok, 1)
        self.assertEqual(a.frames_bad, 0)
        self.assertEqual(a.acks_ok, 1)

    def test_byte_by_byte_delivery(self):
        a = p.FrameAssembler()
        frames = []
        for i in range(0, len(self.frame), 7):
            frames.extend(a.feed(self.frame[i:i + 7]).frames)
        self.assertEqual(frames, [self.frame])
        self.assertEqual(a.frames_ok, 1)

    def test_random_chunks_two_frames_and_at_noise(self):
        rng = random.Random(1234)
        a = p.FrameAssembler()
        blob = b"AT\r\n" + self.frame + b"AT\r\n" + self.ack + self.frame
        got = []
        pos = 0
        while pos < len(blob):
            n = rng.randint(1, 59)
            out = a.feed(blob[pos:pos + n])
            got.extend(out.frames)
            pos += n
        self.assertEqual(got, [self.frame, self.frame])
        self.assertEqual(a.frames_ok, 2)

    def test_corrupt_frame_does_not_swallow_next_frame(self):
        bad = bytearray(self.frame)
        bad[299] ^= 0xFF
        a = p.FrameAssembler()
        out = a.feed(bytes(bad) + self.frame)
        self.assertEqual(out.frames, [self.frame])
        self.assertEqual(out.bad_checksums, 1)
        self.assertEqual(a.frames_bad, 1)
        self.assertEqual(a.frames_ok, 1)

    def test_prefix_that_looks_like_partial_preamble(self):
        a = p.FrameAssembler()
        self.assertEqual(a.feed(b"5555aa" + self.frame[:1]).frames, [])
        self.assertEqual(a.feed(self.frame[1:]).frames, [self.frame])

    def test_new_frame_after_an_abandoned_partial_frame_is_recovered(self):
        # A partial frame that was never completed is discarded when a new
        # preamble arrives; the complete new frame must still be returned.
        a = p.FrameAssembler()
        self.assertEqual(a.feed(self.frame[:100]).frames, [])
        self.assertEqual(a.feed(b"AT\r\n" + self.frame).frames, [self.frame])

    def test_two_frames_in_one_notification(self):
        a = p.FrameAssembler()
        out = a.feed(self.frame + self.frame)
        self.assertEqual(out.frames, [self.frame, self.frame])

    def test_bad_ack_or_echo_is_ignored(self):
        a = p.FrameAssembler()
        echo = p.build_device_info_request()
        out = a.feed(echo + self.frame)
        self.assertEqual(out.frames, [self.frame])
        self.assertEqual(out.acknowledgements, [])
        self.assertEqual(a.acks_ok, 0)


class SafetyTest(unittest.TestCase):
    def test_only_two_request_builders_exist(self):
        self.assertIn("build_request", dir(p))
        self.assertFalse(hasattr(p, "build_write"))
        self.assertEqual(p.ERROR_LABELS_RU[0], "Сопротивление провода")
        self.assertEqual(p.ERROR_LABELS_RU[19], "Пароль настроек всё ещё стандартный")

    def test_error_label_with_unknown_bits(self):
        self.assertEqual(p.active_error_labels(0), [])
        self.assertEqual(p.active_error_labels(1 << 3), [])
        self.assertEqual(p.active_error_labels(1 << 4), ["Батарея полностью заряжена"])


if __name__ == "__main__":
    unittest.main()
