"""Entry point for JK BMS Monitor (Windows desktop application)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __version__
from .ble_service import BleService
from .main_window import APP_NAME, ORG_NAME, MainWindow, resource_path
from .theme import apply_theme


def _write_json(path: str, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jkbms-monitor", description="JK BMS Monitor — телеметрия JK BMS по Bluetooth LE")
    parser.add_argument("--demo", action="store_true", help="Открыть интерфейс на синтетических демо-данных")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--screenshot", metavar="PATH", help=argparse.SUPPRESS)
    parser.add_argument("--scan-json", metavar="PATH", help=argparse.SUPPRESS)
    parser.add_argument("--ble-smoke-test", nargs=2, metavar=("ADDRESS", "PATH"), help=argparse.SUPPRESS)
    parser.add_argument("--ota-check-json", metavar="PATH", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    QCoreApplication.setOrganizationName(ORG_NAME)
    QCoreApplication.setApplicationName(APP_NAME)
    app = QApplication([sys.argv[0]])
    app.setApplicationDisplayName("JK BMS Monitor")
    app.setApplicationVersion(__version__)
    apply_theme(app)
    icon_path = resource_path("assets/app.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    service = BleService()
    service.start()

    # Hidden headless QA hooks. They use the same services as the window and
    # make it possible to verify BLE and GitHub OTA inside the packaged EXE.
    if args.ota_check_json:
        from PySide6.QtCore import QEventLoop, QTimer
        from .ota import OtaService
        ota = OtaService()
        loop = QEventLoop()

        def on_ota_state(st, _msg):
            if st in ("available", "up_to_date", "error"):
                loop.quit()

        ota.stateChanged.connect(on_ota_state)
        QTimer.singleShot(0, ota.check_for_updates)
        QTimer.singleShot(25000, loop.quit)
        loop.exec()
        manifest = ota.info.manifest if ota.info is not None else None
        _write_json(args.ota_check_json, {
            "success": ota.state in ("available", "up_to_date"),
            "current_version": ota.current_version, "state": ota.state, "message": ota.message,
            "manifest_url": ota.manifest_url, "last_error": ota.last_error,
            "available_version": manifest.version if manifest else None,
            "asset_name": manifest.asset_name if manifest else None,
            "sha256": manifest.sha256 if manifest else None,
            "size": manifest.size if manifest else None,
        })
        service.shutdown()
        return 0 if ota.state in ("available", "up_to_date") else 1
    if args.scan_json or args.ble_smoke_test:
        from PySide6.QtCore import QEventLoop, QTimer
        if args.scan_json:
            state = {"devices": []}
            service.devicesUpdated.connect(lambda devices: state.__setitem__("devices", devices))
            loop = QEventLoop()
            service.scanFinished.connect(lambda: loop.quit() if loop.isRunning() else None)
            QTimer.singleShot(0, service.start_scan)
            QTimer.singleShot(20000, loop.quit)
            loop.exec()
            _write_json(args.scan_json, {"devices": state["devices"]})
            service.shutdown()
            return 0 if state["devices"] else 1
        if args.ble_smoke_test:
            address, outfile = args.ble_smoke_test
            state: dict = {"state": "idle", "detail": "", "info": None, "cell": None, "frames": 0, "logs": []}
            loop = QEventLoop()
            finished = False

            def finish():
                nonlocal finished
                if not finished and loop.isRunning():
                    finished = True
                    loop.quit()

            def on_state(st, detail):
                state["state"] = st
                state["detail"] = detail
                if st == "error":
                    finish()

            def on_info(obj):
                state["info"] = {"model": obj.model, "hardware": obj.hardware_version,
                                 "software": obj.software_version,
                                 "layout_hint": obj.layout_hint.value if obj.layout_hint else None}

            def on_cell(obj):
                state["frames"] += 1
                if state["cell"] is None:
                    state["cell"] = {
                        "layout": obj.layout.value, "cells": obj.cell_count,
                        "pack_voltage": obj.pack_voltage, "current": obj.current,
                        "soc": obj.soc, "soh": obj.soh, "error_mask": obj.error_mask,
                        "temps": [v for v in (*obj.temp_sensors, obj.mos_temperature) if v is not None],
                        "balancing_action": obj.balancing_action,
                        "charge_mos": obj.charge_mos, "discharge_mos": obj.discharge_mos,
                        "battery_type": obj.battery_type, "full_charge_capacity": obj.full_charge_capacity,
                        "remaining_capacity": obj.remaining_capacity, "cycle_count": obj.cycle_count,
                        "detail_log_count": obj.detail_log_count, "sleep_timer_seconds": obj.sleep_timer_seconds,
                    }
                    QTimer.singleShot(600, finish)

            service.stateChanged.connect(on_state)
            service.deviceInfo.connect(on_info)
            service.cellInfo.connect(on_cell)
            service.log.connect(lambda level, text: state["logs"].append({"level": level, "text": text}))
            QTimer.singleShot(0, lambda: service.connect_device(address, address, "auto"))
            QTimer.singleShot(25000, finish)
            loop.exec()
            _write_json(outfile, state)
            service.shutdown()
            return 0 if state["cell"] is not None else 1

    window = MainWindow(service, demo_on_start=args.demo)
    window.show()
    if args.screenshot:
        # Hidden QA hook: render the demo dashboard, save a PNG, and exit.
        from PySide6.QtCore import QTimer
        shot = Path(args.screenshot)
        shot.parent.mkdir(parents=True, exist_ok=True)
        window.resize(1480, 1000)

        def capture_and_exit() -> None:
            window.grab().save(str(shot))
            window.close()

        QTimer.singleShot(250, window.enter_demo)
        QTimer.singleShot(1300, capture_and_exit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
