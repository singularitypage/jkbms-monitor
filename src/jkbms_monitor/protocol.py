"""Wire protocol for the JK BMS JK02 Bluetooth LE interface.

The decoder is intentionally read-only: this module can build only the two
telemetry request commands (0x97 device info and 0x96 settings/cell stream).
Layouts and offsets follow the public reverse-engineering documentation from
syssi/esphome-jk-bms (see THIRD_PARTY_NOTICES.md).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
import struct
import time

RESPONSE_PREAMBLE = bytes((0x55, 0xAA, 0xEB, 0x90))
COMMAND_PREAMBLE = bytes((0xAA, 0x55, 0x90, 0xEB))
FRAME_SIZE = 300
COMMAND_FRAME_SIZE = 20
COMMAND_SETTINGS = 0x96       # also starts the stream of cell info frames
COMMAND_DEVICE_INFO = 0x97
ACK_REGISTER = 0xC8
ACK_OK = 0x01


class FrameLayout(str, Enum):
    JK02_24S = "JK02_24S"
    JK02_32S = "JK02_32S"
    JK04 = "JK04"


def checksum(data: bytes | bytearray | memoryview) -> int:
    """JK uses a simple sum of all preceding bytes modulo 256."""
    return sum(data) & 0xFF


def build_request(command: int) -> bytes:
    """Build a 20-byte read-only request frame (no counter, like proven hosts)."""
    if command not in (COMMAND_SETTINGS, COMMAND_DEVICE_INFO):
        raise ValueError(f"Refusing to build unsupported/write command: 0x{command:02X}")
    frame = bytearray(COMMAND_FRAME_SIZE)
    frame[:4] = COMMAND_PREAMBLE
    frame[4] = command
    frame[19] = checksum(frame[:19])
    return bytes(frame)


def build_device_info_request() -> bytes:
    return build_request(COMMAND_DEVICE_INFO)


def build_settings_request() -> bytes:
    return build_request(COMMAND_SETTINGS)


def protocol_for_software(software: str) -> FrameLayout | None:
    """Select a layout the same way as the reference ESPHome component.

    Software >= 11 uses the newer JK02_32S layout; 6..10 uses JK02_24S.
    Firmware older than 6 belongs to the older JK04 register layout.
    """
    match = re.match(r"\s*(\d+)", software or "")
    if not match:
        return None
    major = int(match.group(1))
    if major >= 11:
        return FrameLayout.JK02_32S
    if major >= 6:
        return FrameLayout.JK02_24S
    if major >= 1:
        return FrameLayout.JK04
    return None


def _u16(data: bytes, off: int) -> int:
    return int.from_bytes(data[off:off + 2], "little")


def _i16(data: bytes, off: int) -> int:
    return int.from_bytes(data[off:off + 2], "little", signed=True)


def _u32(data: bytes, off: int) -> int:
    return int.from_bytes(data[off:off + 4], "little")


def _i32(data: bytes, off: int) -> int:
    return int.from_bytes(data[off:off + 4], "little", signed=True)


def _f32(data: bytes, off: int) -> float:
    return struct.unpack_from("<f", data, off)[0]


def _text(data: bytes, off: int, size: int) -> str:
    raw = bytes(data[off:off + size]).split(b"\x00", 1)[0]
    return raw.decode("ascii", "replace").strip()


def _temperature(data: bytes, off: int) -> float | None:
    raw = _i16(data, off)
    if raw == -2000 or raw == 32767 or raw < -600 or raw > 1500:
        return None
    return round(raw * 0.1, 1)


def enable_cells_mask(data: bytes, layout: FrameLayout) -> int:
    if layout is FrameLayout.JK02_32S:
        return _u32(data, 70)
    if layout is FrameLayout.JK02_24S:
        return _u32(data, 54)
    return 0


@dataclass(slots=True, frozen=True)
class CellReading:
    number: int              # 1-based physical cell number as reported by BMS
    voltage: float
    resistance: float        # ohm
    wire_warning: bool = False


@dataclass(slots=True)
class CellInfo:
    received_at: float
    layout: FrameLayout
    frame_counter: int
    cells: list[CellReading]
    pack_voltage: float
    current: float           # + charge, - discharge
    power: float             # W, + charge, - discharge
    soc: int                 # percent
    remaining_capacity: float
    # BMS estimate of the capacity at 100% charge (field at byte 178). This is
    # NOT the configured "Capacity" setting shown by the official app. On old
    # firmware it can be much lower than the nominal setting because of SOH.
    full_charge_capacity: float
    cycle_count: int
    cycle_capacity: float
    soh: int
    balancing_current: float
    balancing_action: int    # 0 off, 1 charging balancer, 2 discharging balancer
    error_mask: int
    wire_warning_mask: int
    min_cell_voltage: float
    max_cell_voltage: float
    average_cell_voltage: float
    delta_cell_voltage: float
    min_cell_number: int
    max_cell_number: int
    mos_temperature: float | None
    temp_sensors: tuple[float | None, float | None, float | None, float | None, float | None]
    charge_mos: bool
    discharge_mos: bool
    heating: bool
    precharge: bool
    charger_plugged: bool | None
    runtime_seconds: int
    temperature_presence_mask: int = 0
    emergency_seconds: int = 0
    charge_status: str | None = None
    battery_type: str | None = None
    # Raw per-slot values are kept so the Status page can show inactive
    # physical slots as "--" (voltage) and 0.000 (wire resistance), just like
    # the mobile app, instead of silently hiding them.
    cell_voltages: tuple[float, ...] = ()
    cell_resistances: tuple[float, ...] = ()
    enabled_cell_mask: int = 0
    detail_log_count: int = 0
    sleep_timer_seconds: int = 0
    switch_status: int = 0
    lcd_alarm: bool = False
    battery_type_code: int | None = None
    charge_status_code: int | None = None

    @property
    def cell_count(self) -> int:
        return len(self.cells)

    @property
    def balancing_label(self) -> str:
        return {0: "выключено", 1: "зарядный балансир", 2: "разрядный балансир"}.get(self.balancing_action, f"код {self.balancing_action}")


@dataclass(slots=True)
class DeviceInfo:
    received_at: float
    frame_counter: int
    model: str
    hardware_version: str
    software_version: str
    uptime_seconds: int
    power_on_count: int
    device_name: str
    manufacturing_date: str
    serial_number: str
    user_data: str
    layout_hint: FrameLayout | None


@dataclass(slots=True)
class BmsSettings:
    received_at: float
    layout: FrameLayout
    frame_counter: int
    cell_uvp: float
    cell_uvpr: float
    cell_ovp: float
    cell_ovpr: float
    balance_trigger_voltage: float
    soc100_voltage: float
    soc0_voltage: float
    request_charge_voltage: float
    request_float_voltage: float
    power_off_voltage: float
    max_charge_current: float
    charge_ocp_delay: int
    charge_ocp_recovery: int
    max_discharge_current: float
    discharge_ocp_delay: int
    discharge_ocp_recovery: int
    short_circuit_recovery: int
    max_balance_current: float
    charge_otp: float
    charge_otp_recovery: float
    discharge_otp: float
    discharge_otp_recovery: float
    charge_utp: float
    charge_utp_recovery: float
    mos_otp: float
    mos_otp_recovery: float
    cell_count: int
    charge_enabled: bool
    discharge_enabled: bool
    balancer_enabled: bool
    nominal_capacity: float
    short_circuit_delay_us: int
    balance_start_voltage: float
    smart_sleep_voltage: float | None
    heating_enabled: bool | None
    heating_start_temp: float | None
    heating_stop_temp: float | None
    discharge_utp: float | None = None
    discharge_utp_recovery: float | None = None
    device_address: int | None = None
    precharge_time: int | None = None
    controls_mask: int | None = None
    smart_sleep_delay: int | None = None


@dataclass(slots=True)
class AssemblerResult:
    frames: list[bytes] = field(default_factory=list)
    acknowledgements: list[int] = field(default_factory=list)
    bad_checksums: int = 0


class FrameAssembler:
    """Reassemble 300-byte responses from arbitrary BLE notification chunks.

    A notification may contain AT text, a 20-byte command acknowledgement, a
    partial frame, several frames, or any combination of those. Invalid frames
    are skipped and parsing resumes at the next response preamble.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.bytes_received = 0
        self.frames_ok = 0
        self.frames_bad = 0
        self.acks_ok = 0
        self.bytes_discarded = 0

    def _discard(self, count: int) -> None:
        if count <= 0:
            return
        del self._buffer[:count]
        self.bytes_discarded += count

    def feed(self, chunk: bytes | bytearray | memoryview) -> AssemblerResult:
        result = AssemblerResult()
        if not chunk:
            return result
        self._buffer.extend(chunk)
        self.bytes_received += len(chunk)
        while self._buffer:
            buf = self._buffer
            rpos = buf.find(RESPONSE_PREAMBLE)
            apos = buf.find(COMMAND_PREAMBLE)
            # Pick the earliest known preamble; everything before it is noise.
            if apos >= 0 and (rpos < 0 or apos < rpos):
                if apos:
                    self._discard(apos)
                if len(self._buffer) < COMMAND_FRAME_SIZE:
                    break
                candidate = bytes(self._buffer[:COMMAND_FRAME_SIZE])
                if (candidate[4] == ACK_REGISTER and candidate[5] == 1
                        and checksum(candidate[:19]) == candidate[19]):
                    result.acknowledgements.append(candidate[6])
                    self.acks_ok += 1
                    del self._buffer[:COMMAND_FRAME_SIZE]
                    continue
                # A command echo or garbage: resynchronise one byte later.
                self._discard(1)
                continue
            if rpos >= 0:
                if rpos:
                    self._discard(rpos)
                if len(self._buffer) < FRAME_SIZE:
                    break
                candidate = bytes(self._buffer[:FRAME_SIZE])
                if checksum(candidate[:FRAME_SIZE - 1]) == candidate[FRAME_SIZE - 1]:
                    result.frames.append(candidate)
                    self.frames_ok += 1
                    del self._buffer[:FRAME_SIZE]
                    continue
                # Wrong checksum: skip this preamble and keep looking, so a
                # corrupt frame cannot swallow the next valid one.
                self.frames_bad += 1
                result.bad_checksums += 1
                self._discard(1)
                continue
            # No preamble: retain only a potential partial preamble at the end.
            keep = 3
            if len(self._buffer) > keep:
                self._discard(len(self._buffer) - keep)
            break
        return result

    def reset(self) -> None:
        self._buffer.clear()


def _require_frame(data: bytes, frame_type: int) -> None:
    if len(data) != FRAME_SIZE:
        raise ValueError(f"Expected a {FRAME_SIZE}-byte frame, got {len(data)}")
    if data[:4] != RESPONSE_PREAMBLE:
        raise ValueError("Bad response preamble")
    if checksum(data[:FRAME_SIZE - 1]) != data[FRAME_SIZE - 1]:
        raise ValueError("Bad checksum")
    if data[4] != frame_type:
        raise ValueError(f"Expected frame type 0x{frame_type:02X}, got 0x{data[4]:02X}")


def parse_device_info(data: bytes, received_at: float | None = None) -> DeviceInfo:
    _require_frame(data, 0x03)
    software = _text(data, 30, 8)
    return DeviceInfo(
        received_at=time.time() if received_at is None else received_at,
        frame_counter=data[5],
        model=_text(data, 6, 16),
        hardware_version=_text(data, 22, 8),
        software_version=software,
        uptime_seconds=_u32(data, 38),
        power_on_count=_u32(data, 42),
        device_name=_text(data, 46, 16),
        manufacturing_date=_text(data, 78, 8),
        serial_number=_text(data, 86, 16),
        user_data=_text(data, 102, 16),
        layout_hint=protocol_for_software(software),
    )


def _parse_jk02_cells(data: bytes, layout: FrameLayout) -> tuple[list[float], list[float], int, int]:
    if layout is FrameLayout.JK02_32S:
        slots, mask_off, res_off, wire_off = 32, 70, 80, 146
    else:
        slots, mask_off, res_off, wire_off = 24, 54, 64, 114
    voltages = [round(_u16(data, 6 + 2 * i) * 0.001, 3) for i in range(slots)]
    resistances = [round(_u16(data, res_off + 2 * i) * 0.001, 3) for i in range(slots)]
    return voltages, resistances, _u32(data, mask_off), _u32(data, wire_off)


def parse_cell_info(data: bytes, layout: FrameLayout, received_at: float | None = None) -> CellInfo:
    _require_frame(data, 0x02)
    if layout is FrameLayout.JK04:
        return _parse_cell_info_jk04(data, received_at)
    if layout not in (FrameLayout.JK02_24S, FrameLayout.JK02_32S):
        raise ValueError(f"Unsupported layout: {layout!r}")
    stamp = time.time() if received_at is None else received_at
    voltages, resistances, enabled_mask, wire_mask = _parse_jk02_cells(data, layout)
    cells: list[CellReading] = []
    for i, voltage in enumerate(voltages):
        if voltage <= 0.05:
            continue
        cells.append(CellReading(number=i + 1, voltage=voltage, resistance=resistances[i],
                                 wire_warning=bool((wire_mask >> i) & 1)))
    if cells:
        min_cell = min(cells, key=lambda c: c.voltage)
        max_cell = max(cells, key=lambda c: c.voltage)
        average = round(sum(c.voltage for c in cells) / len(cells), 5)
        delta = round(max_cell.voltage - min_cell.voltage, 4)
        min_v, max_v = min_cell.voltage, max_cell.voltage
        min_n, max_n = min_cell.number, max_cell.number
    else:
        average = delta = min_v = max_v = 0.0
        min_n = max_n = 0

    # Fields after the cell/resistance arrays use a +32-byte layout extension
    # for JK02_32S and the compact layout (extension 0) for JK02_24S.
    ext = 32 if layout is FrameLayout.JK02_32S else 0
    if layout is FrameLayout.JK02_32S:
        mos_temp = _temperature(data, 144)
        pack_voltage = round(_u32(data, 150) * 0.001, 3)
        current = round(_i32(data, 158) * 0.001, 3)
        temp_sensors = (_temperature(data, 162), _temperature(data, 164), _temperature(data, 258),
                        _temperature(data, 256), _temperature(data, 254))
        error_mask = _u32(data, 166)
        balancing_current = round(_i16(data, 170) * 0.001, 3)
        balancing_action = data[172]
        soc = data[173]
        remaining = round(_u32(data, 174) * 0.001, 3)
        full_capacity = round(_u32(data, 178) * 0.001, 3)
        cycles = _u32(data, 182)
        cycle_capacity = round(_u32(data, 186) * 0.001, 3)
        soh = data[190]
        precharge = bool(data[191])
        runtime = _u32(data, 194)
        charge_mos = bool(data[198])
        discharge_mos = bool(data[199])
        temp_presence = data[214]
        heating = bool(data[215])
        emergency = _u16(data, 218)
        charger_plugged: bool | None = bool(data[245])
    else:
        mos_temp = _temperature(data, 134)
        pack_voltage = round(_u32(data, 118) * 0.001, 3)
        current = round(_i32(data, 126) * 0.001, 3)
        temp_sensors = (_temperature(data, 130), _temperature(data, 132), None, None, None)
        error_mask = _u16(data, 136)
        balancing_current = round(_i16(data, 138) * 0.001, 3)
        balancing_action = data[140]
        soc = data[141]
        remaining = round(_u32(data, 142) * 0.001, 3)
        full_capacity = round(_u32(data, 146) * 0.001, 3)
        cycles = _u32(data, 150)
        cycle_capacity = round(_u32(data, 154) * 0.001, 3)
        soh = data[158]
        precharge = bool(data[159])
        runtime = _u32(data, 162)
        charge_mos = bool(data[166])
        discharge_mos = bool(data[167])
        temp_presence = data[182]
        heating = bool(data[183])
        emergency = _u16(data, 186)
        charger_plugged = bool(data[213])

    # Official-app Status fields (all verified against fresh JK-BD6A24S15P
    # frames: details log 2174, sleep timer 86400 s, NCM/NCA, LCD alarm).
    detail_log_count = _u32(data, 234 + ext)
    sleep_timer_seconds = _u32(data, 238 + ext)
    battery_type_code = data[243 + ext]
    charge_status_code = data[248 + ext]
    switch_status = data[249 + ext]
    battery_type = {0: "LFP", 1: "NCM/NCA", 2: "LTO"}.get(battery_type_code)
    charge_status = {0: "Bulk", 1: "Absorption", 2: "Float"}.get(charge_status_code)

    return CellInfo(
        received_at=stamp, layout=layout, frame_counter=data[5], cells=cells,
        pack_voltage=pack_voltage, current=current,
        power=round(pack_voltage * current, 2), soc=soc,
        remaining_capacity=remaining, full_charge_capacity=full_capacity, cycle_count=cycles,
        cycle_capacity=cycle_capacity, soh=soh, balancing_current=balancing_current,
        balancing_action=balancing_action, error_mask=error_mask, wire_warning_mask=wire_mask,
        min_cell_voltage=min_v, max_cell_voltage=max_v, average_cell_voltage=average,
        delta_cell_voltage=delta, min_cell_number=min_n, max_cell_number=max_n,
        mos_temperature=mos_temp, temp_sensors=temp_sensors,
        charge_mos=charge_mos, discharge_mos=discharge_mos, heating=heating,
        precharge=precharge, charger_plugged=charger_plugged, runtime_seconds=runtime,
        temperature_presence_mask=temp_presence, emergency_seconds=emergency,
        charge_status=charge_status, battery_type=battery_type,
        cell_voltages=tuple(voltages), cell_resistances=tuple(resistances),
        enabled_cell_mask=enabled_mask, detail_log_count=detail_log_count,
        sleep_timer_seconds=sleep_timer_seconds, switch_status=switch_status,
        lcd_alarm=bool(switch_status & 1), battery_type_code=battery_type_code,
        charge_status_code=charge_status_code,
    )


def _parse_cell_info_jk04(data: bytes, received_at: float | None) -> CellInfo:
    """Best-effort telemetry for the old JK04 model (no SOC/current in frame)."""
    stamp = time.time() if received_at is None else received_at
    voltages = [_f32(data, 6 + 4 * i) for i in range(24)]
    resistances = [_f32(data, 102 + 4 * i) for i in range(24)]
    wire_mask = _u32(data, 210)
    cells: list[CellReading] = []
    for i, voltage in enumerate(voltages):
        if not (0.05 < voltage < 10.0):
            continue
        res = resistances[i]
        if not (0.0 <= res < 10.0):
            res = 0.0
        cells.append(CellReading(i + 1, round(voltage, 4), round(res, 4), bool((wire_mask >> i) & 1)))
    if cells:
        min_cell = min(cells, key=lambda c: c.voltage)
        max_cell = max(cells, key=lambda c: c.voltage)
        average = round(sum(c.voltage for c in cells) / len(cells), 5)
        delta = round(max_cell.voltage - min_cell.voltage, 4)
        min_v, max_v, min_n, max_n = min_cell.voltage, max_cell.voltage, min_cell.number, max_cell.number
        pack_voltage = round(sum(c.voltage for c in cells), 3)
    else:
        average = delta = min_v = max_v = pack_voltage = 0.0
        min_n = max_n = 0
    try:
        balancing_current = round(_f32(data, 222), 3)
        if abs(balancing_current) > 20.0:
            balancing_current = 0.0
    except Exception:
        balancing_current = 0.0
    return CellInfo(
        received_at=stamp, layout=FrameLayout.JK04, frame_counter=data[5], cells=cells,
        pack_voltage=pack_voltage, current=0.0, power=0.0, soc=0,
        remaining_capacity=0.0, full_charge_capacity=0.0, cycle_count=0, cycle_capacity=0.0, soh=0,
        balancing_current=balancing_current, balancing_action=data[220], error_mask=0,
        wire_warning_mask=wire_mask, min_cell_voltage=min_v, max_cell_voltage=max_v,
        average_cell_voltage=average, delta_cell_voltage=delta, min_cell_number=min_n,
        max_cell_number=max_n, mos_temperature=None, temp_sensors=(None, None, None, None, None),
        charge_mos=bool(data[221] & 1), discharge_mos=bool(data[221] & 2), heating=False,
        precharge=False, charger_plugged=None, runtime_seconds=_u32(data, 286),
        cell_voltages=tuple(round(v, 4) for v in voltages),
        cell_resistances=tuple(round(r, 4) for r in resistances),
    )


def _voltage_001(data: bytes, off: int) -> float:
    return round(_u32(data, off) * 0.001, 3)


def _current_001(data: bytes, off: int) -> float:
    return round(_u32(data, off) * 0.001, 3)


def _temp_01(data: bytes, off: int) -> float:
    return round(_i32(data, off) * 0.1, 1)


def parse_settings(data: bytes, layout: FrameLayout, received_at: float | None = None) -> BmsSettings:
    _require_frame(data, 0x01)
    if layout not in (FrameLayout.JK02_24S, FrameLayout.JK02_32S):
        raise ValueError(f"Settings decoding is not supported for {layout.value}")
    stamp = time.time() if received_at is None else received_at
    s = FrameLayout.JK02_32S is layout
    return BmsSettings(
        received_at=stamp, layout=layout, frame_counter=data[5],
        cell_uvp=_voltage_001(data, 10), cell_uvpr=_voltage_001(data, 14),
        cell_ovp=_voltage_001(data, 18), cell_ovpr=_voltage_001(data, 22),
        balance_trigger_voltage=_voltage_001(data, 26),
        soc100_voltage=_voltage_001(data, 30), soc0_voltage=_voltage_001(data, 34),
        request_charge_voltage=_voltage_001(data, 38), request_float_voltage=_voltage_001(data, 42),
        power_off_voltage=_voltage_001(data, 46), max_charge_current=_voltage_001(data, 50),
        charge_ocp_delay=_u32(data, 54), charge_ocp_recovery=_u32(data, 58),
        max_discharge_current=_voltage_001(data, 62), discharge_ocp_delay=_u32(data, 66),
        discharge_ocp_recovery=_u32(data, 70), short_circuit_recovery=_u32(data, 74),
        max_balance_current=_voltage_001(data, 78),
        charge_otp=_temp_01(data, 82), charge_otp_recovery=_temp_01(data, 86),
        discharge_otp=_temp_01(data, 90), discharge_otp_recovery=_temp_01(data, 94),
        charge_utp=_temp_01(data, 98), charge_utp_recovery=_temp_01(data, 102),
        mos_otp=_temp_01(data, 106), mos_otp_recovery=_temp_01(data, 110),
        cell_count=data[114], charge_enabled=bool(data[118]), discharge_enabled=bool(data[122]),
        balancer_enabled=bool(data[126]), nominal_capacity=_voltage_001(data, 130),
        short_circuit_delay_us=_u32(data, 134), balance_start_voltage=_voltage_001(data, 138),
        smart_sleep_voltage=round(_u32(data, 6) * 0.001, 3) if s else None,
        heating_enabled=bool(data[282] & 1) if s else None,
        heating_start_temp=float(int.from_bytes(data[284:285], "little", signed=True)) if s else None,
        heating_stop_temp=float(int.from_bytes(data[285:286], "little", signed=True)) if s else None,
        discharge_utp=float(int.from_bytes(data[296:297], "little", signed=True)) if s else None,
        discharge_utp_recovery=float(int.from_bytes(data[297:298], "little", signed=True)) if s else None,
        device_address=_u32(data, 270) if s else None,
        precharge_time=_u32(data, 274) if s else None,
        controls_mask=_u16(data, 282) if s else None,
        smart_sleep_delay=data[286] if s else None,
    )


ERROR_LABELS_RU: dict[int, str] = {
    0: "Сопротивление провода",
    1: "Перегрев MOSFET",
    2: "Число ячеек не совпадает с настройками",
    4: "Батарея полностью заряжена",
    5: "Перенапряжение батареи",
    6: "Перегрузка по току заряда",
    7: "КЗ при заряде",
    8: "Перегрев при заряде",
    9: "Переохлаждение при заряде",
    10: "Ошибка связи с сопроцессором",
    11: "Недонапряжение ячейки",
    12: "Недонапряжение батареи",
    13: "Перегрузка по току разряда",
    14: "КЗ при разряде",
    15: "Перегрев при разряде",
    16: "Неисправность MOSFET заряда",
    17: "Неисправность MOSFET разряда",
    18: "GPS отключён",
    19: "Пароль настроек всё ещё стандартный",
    20: "Ошибка отключения разряда",
    21: "Перегрев батареи",
    22: "Неисправность датчика температуры",
    23: "Ошибка модуля ограничения тока",
    24: "Не удалось снять защиту от КЗ",
    25: "Перегрузка по току разряда II",
    26: "Перегрузка по току разряда III",
    27: "Температура разряда ниже допустимой",
    28: "GPS-блокировка",
}


def active_error_labels(mask: int) -> list[str]:
    return [label for bit, label in ERROR_LABELS_RU.items() if (mask >> bit) & 1]


def format_float_ru(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")

