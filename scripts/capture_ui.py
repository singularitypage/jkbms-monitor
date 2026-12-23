"""Capture full-window screenshots of the v2 Fluent app (demo mode only)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication

from jkbms_monitor.ble_service import BleService
from jkbms_monitor.main_window import APP_NAME, ORG_NAME, MainWindow
from jkbms_monitor.theme import apply_theme


def pump(ms: int = 100) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    cfg_dir = Path(tempfile.mkdtemp(prefix="jkbms-ui-"))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg_dir))
    QCoreApplication.setOrganizationName(ORG_NAME)
    QCoreApplication.setApplicationName(APP_NAME)
    QSettings(ORG_NAME, APP_NAME).setValue("auto_update_check", False)
    app = QApplication([sys.argv[0]])
    apply_theme(app)
    service = BleService()
    service.start()
    window = MainWindow(service)
    window.resize(1480, 1000)
    window.show()
    pump(250)
    window.grab().save(str(out / "01-onboarding.png"))
    window.enter_demo()
    pump(450)
    window.grab().save(str(out / "02-home.png"))
    window._switch_page(1)
    pump(220)
    window.grab().save(str(out / "03-status.png"))
    window._switch_page(2)
    pump(220)
    window.grab().save(str(out / "04-settings.png"))
    window._switch_page(3)
    pump(220)
    window.grab().save(str(out / "05-diagnostics.png"))
    window._switch_page(0)
    window.home_page.chart_toggle.setChecked(True)
    pump(180)
    window.home_page.grab().save(str(out / "06-home-chart.png"))
    window.close()
    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
