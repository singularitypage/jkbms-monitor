"""Read-only live probe: connect to a known BLE address, print GATT, request 0x97/0x96.

Nothing is written to the BMS. Only the two telemetry request frames from protocol.py are sent.
Usage: python tools/ble_probe.py ADDRESS [seconds] [output.json]
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jkbms_monitor.protocol import (  # noqa: E402
    FrameAssembler, FrameLayout, build_device_info_request, build_settings_request,
    parse_cell_info, parse_device_info, parse_settings,
)
from jkbms_monitor.ble_service import short_uuid  # noqa: E402


async def main() -> int:
    from bleak import BleakClient, BleakScanner
    address = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 14.0
    output = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "_research" / "probe_live.json"
    print("Scanning for", address, flush=True)
    device = await BleakScanner.find_device_by_address(address, timeout=10.0)
    print("device:", device, flush=True)
    if device is None:
        return 2
    disconnected = asyncio.Event()

    def on_disc(*args):
        print("DISCONNECTED", repr(args), flush=True)
        disconnected.set()

    client = BleakClient(device, disconnected_callback=on_disc)
    print("connecting...", flush=True)
    await client.connect(timeout=20.0)
    print("connected:", client.is_connected, "mtu:", getattr(client, "mtu_size", "?"), flush=True)
    chars = []
    for service in client.services:
        print("SERVICE", service.uuid, "handle", getattr(service, "handle", "?"), "end", getattr(service, "end_handle", "?"), flush=True)
        for char in service.characteristics:
            chars.append((service, char))
            print("  CHAR", char.uuid, "handle", hex(getattr(char, "handle", 0)), "props", list(char.properties), "desc", getattr(char, "description", ""), flush=True)
        for desc in getattr(service, "descriptors", []):
            print("   DESC", desc.uuid, "handle", hex(getattr(desc, "handle", 0)), flush=True)

    notify = None
    write = None
    for service, char in chars:
        uid = short_uuid(str(char.uuid))
        props = {str(p).lower() for p in char.properties}
        if uid == "ffe1" and ({"notify", "indicate"} & props):
            notify = char
        if uid == "ffe1" and ({"write", "write-without-response"} & props):
            write = char
    if notify is None or write is None:
        print("FAIL: FFE1 notify/write not found", flush=True)
        await client.disconnect()
        return 3
    print("choose notify handle", hex(notify.handle), "write handle", hex(write.handle), flush=True)

    assembler = FrameAssembler()
    records = []
    raw_notifications = []
    start = time.monotonic()
    state = {"protocol": None, "info": None, "cell_seen": 0, "settings_seen": 0}
    pending = {}

    def process_frame(frame: bytes) -> None:
        ftype = frame[4]
        now = time.time()
        print("FRAME type=0x%02X counter=%d len=%d checksum=OK" % (ftype, frame[5], len(frame)), flush=True)
        rec = {"t": now, "type": ftype, "counter": frame[5], "hex": frame.hex()}
        records.append(rec)
        try:
            if ftype == 0x03:
                info = parse_device_info(frame, now)
                state["info"] = info
                print("  DEVICE", info.model, "HW", info.hardware_version, "SW", info.software_version, "hint", info.layout_hint, "name", info.device_name, flush=True)
                if state["protocol"] is None and info.layout_hint is not None:
                    state["protocol"] = info.layout_hint
                    for t, f in list(pending.items()):
                        pending.pop(t, None)
                        decode(t, f, now)
            elif ftype in (0x01, 0x02):
                if state["protocol"] is None:
                    pending[ftype] = frame
                    print("  pending until protocol known", flush=True)
                else:
                    decode(ftype, frame, now)
        except Exception as exc:
            print("  PARSE ERROR", repr(exc), flush=True)

    def decode(ftype: int, frame: bytes, now: float) -> None:
        if ftype == 0x02:
            c = parse_cell_info(frame, state["protocol"], now)
            state["cell_seen"] += 1
            print(f"  CELLS {len(c.cells)} pack={c.pack_voltage}V I={c.current}A SOC={c.soc}% min/max={c.min_cell_voltage}/{c.max_cell_voltage} delta={c.delta_cell_voltage} T={c.temp_sensors} MOS={c.mos_temperature} errors=0x{c.error_mask:08X} balance={c.balancing_action} charge={c.charge_mos} discharge={c.discharge_mos}", flush=True)
            if state["cell_seen"] == 1:
                rec = {"decoded_cells": {"voltages": [x.voltage for x in c.cells], "resistances": [x.resistance for x in c.cells], "pack_voltage": c.pack_voltage, "current": c.current, "soc": c.soc, "soh": c.soh, "cycles": c.cycle_count, "temp_sensors": list(c.temp_sensors)}}
                records.append(rec)
        elif ftype == 0x01:
            try:
                s = parse_settings(frame, state["protocol"], now)
            except Exception as exc:
                print("  SETTINGS PARSE ERROR", repr(exc), flush=True)
                return
            state["settings_seen"] += 1
            print(f"  SETTINGS cells={s.cell_count} UVP={s.cell_uvp} OVP={s.cell_ovp} Imax={s.max_charge_current}/{s.max_discharge_current} capacity={s.nominal_capacity} charge_enabled={s.charge_enabled} discharge_enabled={s.discharge_enabled} balancer={s.balancer_enabled}", flush=True)

    def on_notify(_sender, data):
        data = bytes(data)
        raw_notifications.append({"t": time.time(), "hex": data.hex()})
        result = assembler.feed(data)
        print("NOTIFY len=%d head=%s" % (len(data), data[:24].hex(" ")), flush=True)
        if result.bad_checksums:
            print("  BAD CHECKSUMS", result.bad_checksums, flush=True)
        for status in result.acknowledgements:
            print("  ACK status=0x%02X" % status, flush=True)
        for frame in result.frames:
            process_frame(frame)

    await client.start_notify(notify, on_notify)
    print("notifications started", flush=True)

    async def send(payload: bytes, label: str) -> None:
        try:
            await client.write_gatt_char(write, payload, response=False)
            print("TX", label, "without response", payload.hex(" "), flush=True)
        except Exception as exc:
            print("write no-response failed:", repr(exc), "-> try with response", flush=True)
            await client.write_gatt_char(write, payload, response=True)
            print("TX", label, "with response", payload.hex(" "), flush=True)

    await send(build_device_info_request(), "0x97 device info")
    await asyncio.sleep(0.5)
    await send(build_settings_request(), "0x96 settings/cells")
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not disconnected.is_set():
        await asyncio.sleep(0.25)
        if state["cell_seen"] >= 3 and state["settings_seen"] >= 1 and state["info"] is not None:
            # Grab a couple more snapshots, then stop.
            if time.monotonic() - start > 6.0:
                break
    print("SUMMARY cells", state["cell_seen"], "settings", state["settings_seen"], "info", bool(state["info"]), "protocol", state["protocol"], "bytes", assembler.bytes_received, "bad", assembler.frames_bad, "acks", assembler.acks_ok, flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"address": address, "protocol": str(state["protocol"]), "bytes": assembler.bytes_received, "frames_ok": assembler.frames_ok, "frames_bad": assembler.frames_bad, "acks": assembler.acks_ok, "records": records, "raw_notifications": raw_notifications}, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        await client.stop_notify(notify)
    except Exception:
        pass
    await client.disconnect()
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
