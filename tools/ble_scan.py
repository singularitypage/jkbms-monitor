"""Quick command-line BLE scan with the same candidate rules as the app."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def run(timeout: float) -> int:
    from bleak import BleakScanner
    from jkbms_monitor.ble_service import _adv_device_dict

    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    devices = [_adv_device_dict(str(address), pair) for address, pair in (found or {}).items()]
    devices.sort(key=lambda d: (not d["candidate"], -d["rssi"], d["name"].lower()))
    print(json.dumps(devices, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan nearby Bluetooth LE devices and mark JK BMS candidates")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()
    try:
        return asyncio.run(run(args.timeout))
    except Exception as exc:
        print(f"BLE scan failed: {exc!r}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
