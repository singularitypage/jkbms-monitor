"""Clearly-labelled synthetic telemetry for previewing the UI without hardware.

Nothing in this module talks to a BMS. Values emulate a 17S NCM/NCA scooter
pack with a JK-BD6A24S15P-class BMS (same model as the author's battery, but
entirely invented numbers). The app displays a permanent amber DEMO badge.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QObject, QTimer, Signal

from .protocol import BmsSettings, CellInfo, CellReading, DeviceInfo, FrameLayout


DEMO_MODEL = DeviceInfo(
    received_at=0.0, frame_counter=0, model="JK-BD6A24S15P", hardware_version="20H",
    software_version="20.27", uptime_seconds=14_419_639, power_on_count=42,
    device_name="JKBMS-DEMO-17S", manufacturing_date="DEMO", serial_number="DEMO-000017S",
    user_data="Демо-режим", layout_hint=FrameLayout.JK02_32S,
)


def make_demo_settings(stamp: float | None = None) -> BmsSettings:
    return BmsSettings(
        received_at=stamp or time.time(), layout=FrameLayout.JK02_32S, frame_counter=1,
        cell_uvp=2.820, cell_uvpr=2.850, cell_ovp=4.200, cell_ovpr=4.170,
        balance_trigger_voltage=0.010, soc100_voltage=4.180, soc0_voltage=2.840,
        request_charge_voltage=4.190, request_float_voltage=4.100, power_off_voltage=2.800,
        max_charge_current=150.0, charge_ocp_delay=60, charge_ocp_recovery=60,
        max_discharge_current=150.0, discharge_ocp_delay=300, discharge_ocp_recovery=60,
        short_circuit_recovery=5, max_balance_current=0.6,
        charge_otp=70.0, charge_otp_recovery=60.0, discharge_otp=70.0, discharge_otp_recovery=60.0,
        charge_utp=-10.0, charge_utp_recovery=0.0, mos_otp=80.0, mos_otp_recovery=70.0,
        cell_count=17, charge_enabled=True, discharge_enabled=True, balancer_enabled=True,
        nominal_capacity=50.0, short_circuit_delay_us=5, balance_start_voltage=3.000,
        smart_sleep_voltage=4.150, heating_enabled=False, heating_start_temp=-10.0,
        heating_stop_temp=0.0, discharge_utp=-35.0, discharge_utp_recovery=-30.0,
        device_address=1, precharge_time=0, controls_mask=0x1090, smart_sleep_delay=24,
    )


_DEMO_OFFSETS = [-0.014, -0.012, -0.009, -0.006, -0.004, -0.002, 0.000, 0.002, 0.004,
                 0.006, 0.009, 0.012, 0.014, 0.017, -0.008, -0.003, 0.001]
_DEMO_RES_OHM = [0.336, 0.335, 0.346, 0.350, 0.349, 0.350, 0.343, 0.342, 0.347,
                 0.343, 0.346, 0.347, 0.340, 0.338, 0.336, 0.339, 0.353]


def make_demo_cell(step: int = 0, stamp: float | None = None) -> CellInfo:
    """Return one deterministic simulated snapshot. step is seconds since start."""
    stamp = time.time() if stamp is None else stamp
    soc = max(1, min(100, int(round(64.0 + step * 0.0015 + 0.12 * math.sin(step / 15.0)))))
    current = round(7.85 + 0.90 * math.sin(step / 8.0) + 0.20 * math.sin(step / 2.2), 3)
    base = 3.748 + 0.005 * math.sin(step / 28.0) + 0.000006 * step
    wave = 0.003 * math.sin(step / 11.0)
    cells = [CellReading(i + 1, round(base + _DEMO_OFFSETS[i] + wave * (1 if i % 2 else -1), 3),
                         round(_DEMO_RES_OHM[i], 3), False) for i in range(17)]
    raw_v = [c.voltage for c in cells] + [0.0] * (32 - len(cells))
    raw_r = [c.resistance for c in cells] + [0.0] * (32 - len(cells))
    min_cell = min(cells, key=lambda c: c.voltage)
    max_cell = max(cells, key=lambda c: c.voltage)
    avg = round(sum(c.voltage for c in cells) / len(cells), 5)
    pack = round(sum(c.voltage for c in cells), 3)
    therm = lambda base_v, amp, phase: round(base_v + amp * math.sin(step / 19.0 + phase), 1)
    full_capacity = 48.0  # BMS estimate; configured nominal is 50.0 Ah
    return CellInfo(
        received_at=stamp, layout=FrameLayout.JK02_32S, frame_counter=step % 256, cells=cells,
        pack_voltage=pack, current=current, power=round(pack * current, 2), soc=soc,
        remaining_capacity=round(full_capacity * soc / 100.0, 3), full_charge_capacity=full_capacity,
        cycle_count=84, cycle_capacity=3840.6, soh=96, balancing_current=0.000,
        balancing_action=0, error_mask=0, wire_warning_mask=0,
        min_cell_voltage=min_cell.voltage, max_cell_voltage=max_cell.voltage,
        average_cell_voltage=avg, delta_cell_voltage=round(max_cell.voltage - min_cell.voltage, 4),
        min_cell_number=min_cell.number, max_cell_number=max_cell.number,
        mos_temperature=therm(28.9, 1.2, 0.4),
        temp_sensors=(therm(25.7, 0.4, 0.0), therm(22.6, 0.35, 1.2), None, None, None),
        charge_mos=True, discharge_mos=True, heating=False, precharge=False,
        charger_plugged=False, runtime_seconds=1_473_120, temperature_presence_mask=0x07,
        emergency_seconds=0, charge_status="Bulk", battery_type="NCM/NCA",
        cell_voltages=tuple(round(v, 3) for v in raw_v),
        cell_resistances=tuple(round(r, 3) for r in raw_r),
        enabled_cell_mask=(1 << 17) - 1, detail_log_count=2174, sleep_timer_seconds=86400,
        switch_status=0, lcd_alarm=False, battery_type_code=1, charge_status_code=0,
    )


def initial_history(count: int = 72) -> list[CellInfo]:
    now = time.time()
    return [make_demo_cell(-count + i, now - (count - i)) for i in range(count)]


def history_samples(cells: list[CellInfo]) -> list[dict]:
    return [{"t": c.received_at, "voltage": c.pack_voltage, "current": c.current, "soc": c.soc}
            for c in cells]


class DemoSource(QObject):
    """Emits one new simulated snapshot per second and keeps a short history."""

    cell = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.step = 0
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    def start(self) -> None:
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()

    def _tick(self) -> None:
        self.step += 1
        self.cell.emit(make_demo_cell(self.step))
