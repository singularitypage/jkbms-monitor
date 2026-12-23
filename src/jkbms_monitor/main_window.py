"""Fluent shell for JK BMS Monitor 2.0: official-app navigation, live pages and OTA."""
from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import __version__
from .ble_service import BleService
from .demo import DEMO_MODEL, DemoSource, history_samples, initial_history, make_demo_settings
from .icons import icon
from .ota import OtaService
from .pages_diagnostics import DiagnosticsPage
from .pages_home import HomePage
from .pages_settings import GITHUB_URL, SettingsPage
from .pages_status import StatusPage
from .scan_dialog import ScanDialog
from .theme import P
from .update_dialog import UpdateDialog
from .widgets import HLine, IconBadge, Pill, fmt_uptime, repolish

ORG_NAME = "JKBmsMonitor"
APP_NAME = "JkBmsMonitor"
VALID_PROTOCOL_MODES = ("auto", "JK02_32S", "JK02_24S")


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative


class BackdropWidget(QWidget):
    """A subtly tinted Fluent-like backdrop, painted in code (no bitmap needed)."""

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(P.bg))
        teal = QRadialGradient(QPointF(w * 0.15, h * 0.02), max(420.0, w * 0.62))
        teal.setColorAt(0.0, QColor(27, 111, 98, 52))
        teal.setColorAt(0.55, QColor(20, 64, 66, 20))
        teal.setColorAt(1.0, QColor(8, 17, 26, 0))
        p.fillRect(self.rect(), teal)
        blue = QRadialGradient(QPointF(w * 0.93, h * 0.80), max(360.0, w * 0.5))
        blue.setColorAt(0.0, QColor(32, 92, 144, 30))
        blue.setColorAt(1.0, QColor(8, 17, 26, 0))
        p.fillRect(self.rect(), blue)
        p.end()


class MainWindow(QMainWindow):
    def __init__(self, service: BleService, demo_on_start: bool = False) -> None:
        super().__init__()
        self.service = service
        self.settings = QSettings(ORG_NAME, APP_NAME)
        self.ota = OtaService(self)
        self.setWindowTitle("JK BMS Monitor")
        self.setMinimumSize(1180, 760)
        self.resize(1480, 960)
        icon_file = resource_path("assets/app.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))

        self._state = "disconnected"
        self._detail = ""
        self._manual_disconnect = False
        self._active_address = ""
        self._active_name = ""
        self._last_address = str(self.settings.value("last_address", "") or "")
        self._last_name = str(self.settings.value("last_name", "") or "")
        self._protocol_mode = str(self.settings.value("protocol_mode", "auto") or "auto")
        if self._protocol_mode not in VALID_PROTOCOL_MODES:
            self._protocol_mode = "auto"
        self._raw_logging = bool(self.settings.value("raw_logging", False, type=bool))
        self._auto_update_check = bool(self.settings.value("auto_update_check", True, type=bool))
        self._device_info = None
        self._cell_info = None
        self._settings_obj = None
        self._history: list[dict] = []
        self._stats: dict = {}
        self._logs: list[dict] = []
        self._last_data_wall = 0.0
        self._stale = False
        self._rssi: int | None = None
        self._demo_active = False
        self._demo_source: DemoSource | None = None
        self._error_shown_for_detail = ""
        self._scan_dialog: ScanDialog | None = None
        self._update_exit = False
        self._last_update_progress = -1

        self._build_ui()
        self._connect_service()
        self.service.set_raw_logging(self._raw_logging)
        self.diagnostics.set_raw_logging(self._raw_logging)
        self.diagnostics.set_protocol_mode(self._protocol_mode)
        self.settings_page.set_auto_check(self._auto_update_check)

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._on_tick)
        self._clock.start()

        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

        self.home_page.set_last_device(self._last_name, self._last_address)
        self._switch_page(0)
        self._refresh_update_button()
        self._update_connection_ui()

        QTimer.singleShot(1000, self._maybe_auto_check_updates)
        if demo_on_start:
            QTimer.singleShot(50, self.enter_demo)
        elif bool(self.settings.value("auto_connect", False, type=bool)) and self._last_address:
            QTimer.singleShot(700, self._auto_connect)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = BackdropWidget()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        self.pages = QStackedWidget()
        host = QWidget()
        host.setObjectName("pageCanvas")
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(22, 0, 18, 6)
        host_layout.setSpacing(0)
        host_layout.addWidget(self.pages)
        outer.addWidget(host, 1)

        self.home_page = HomePage()
        self.status_page = StatusPage()
        self.settings_page = SettingsPage()
        self.diagnostics = DiagnosticsPage()
        self.pages.addWidget(self.home_page)
        self.pages.addWidget(self.status_page)
        self.pages.addWidget(self.settings_page)
        self.pages.addWidget(self.diagnostics)

        self.home_page.scanRequested.connect(self.open_scan_dialog)
        self.home_page.lastConnectRequested.connect(self._connect_last)
        self.home_page.demoRequested.connect(self.enter_demo)
        self.status_page.scanRequested.connect(self.open_scan_dialog)
        self.settings_page.checkUpdatesRequested.connect(self.open_updates)
        self.settings_page.autoCheckChanged.connect(self._on_auto_check_changed)
        self.diagnostics.refreshRequested.connect(self._on_refresh_clicked)
        self.diagnostics.saveRequested.connect(self._save_diagnostics)
        self.diagnostics.clearRequested.connect(self._clear_log)
        self.diagnostics.protocolModeChanged.connect(self._on_protocol_mode_changed)
        self.diagnostics.rawLoggingChanged.connect(self._on_raw_logging_changed)

        self.update_dialog = UpdateDialog(self.ota, self)
        self.update_dialog.installRequested.connect(self._install_update_and_close)

        outer.addWidget(self._build_bottom_dock())

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("appHeader")
        lay = QHBoxLayout(header)
        lay.setContentsMargins(22, 12, 22, 6)
        lay.setSpacing(11)

        lay.addWidget(IconBadge("battery", P.accent, P.accent_dark, 40, 22))
        brand = QVBoxLayout()
        brand.setSpacing(0)
        bn = QLabel("JK BMS Monitor")
        bn.setStyleSheet("font-size: 17px; font-weight: 700; color: #F5FAFD;")
        bt = QLabel("FLUENT DESKTOP")
        bt.setObjectName("brandTag")
        brand.addWidget(bn)
        brand.addWidget(bt)
        lay.addLayout(brand)
        lay.addSpacing(4)
        sep = QFrame()
        sep.setFixedSize(1, 32)
        sep.setStyleSheet(f"background-color: {P.border}; border: none;")
        lay.addWidget(sep)
        lay.addSpacing(4)

        self.device_icon = IconBadge("bluetooth", P.blue, P.blue_dark, 38, 20)
        lay.addWidget(self.device_icon)
        device_col = QVBoxLayout()
        device_col.setSpacing(0)
        device_row = QHBoxLayout()
        device_row.setSpacing(8)
        self.device_name_label = QLabel("BMS не подключена")
        self.device_name_label.setObjectName("headerDeviceName")
        device_row.addWidget(self.device_name_label)
        self.connection_pill = Pill("Не подключено", "neutral", dot=True)
        device_row.addWidget(self.connection_pill)
        device_row.addStretch(1)
        device_col.addLayout(device_row)
        self.device_sub_label = QLabel("Включите BMS и нажмите «Найти BMS»")
        self.device_sub_label.setObjectName("headerDeviceSub")
        self.device_sub_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        device_col.addWidget(self.device_sub_label)
        lay.addLayout(device_col, 1)

        self.update_button = QPushButton("Обновления")
        self.update_button.setObjectName("secondary")
        self.update_button.setIcon(icon("download", P.text))
        self.update_button.setIconSize(QSize(15, 15))
        self.update_button.setToolTip("Обновления приложения через GitHub Releases (OTA)")
        self.update_button.clicked.connect(self.open_updates)
        lay.addWidget(self.update_button)

        self.diagnostics_button = QPushButton("Диагностика")
        self.diagnostics_button.setObjectName("secondary")
        self.diagnostics_button.setIcon(icon("pulse", P.text))
        self.diagnostics_button.setIconSize(QSize(15, 15))
        self.diagnostics_button.setCheckable(True)
        self.diagnostics_button.clicked.connect(self._on_diagnostics_button)
        lay.addWidget(self.diagnostics_button)

        self.connect_button = QPushButton("Найти BMS")
        self.connect_button.setObjectName("primary")
        self.connect_button.setIcon(icon("search", P.accent_text))
        self.connect_button.setIconSize(QSize(16, 16))
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.clicked.connect(self._on_connect_button)
        lay.addWidget(self.connect_button)
        return header

    def _build_bottom_dock(self) -> QWidget:
        dock = QFrame()
        dock.setObjectName("bottomDock")
        dock.setFixedHeight(72)
        lay = QHBoxLayout(dock)
        lay.setContentsMargins(22, 5, 22, 6)
        lay.setSpacing(8)

        left = QHBoxLayout()
        left.setSpacing(8)
        left.addWidget(Pill("ТОЛЬКО ЧТЕНИЕ", "info", dot=False))
        left_hint = QLabel("BMS не изменяется")
        left_hint.setObjectName("brandFoot")
        left.addWidget(left_hint)
        lay.addLayout(left, 1)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons: list[tuple[QToolButton, str]] = []
        for idx, (label, icon_name) in enumerate((("Главная", "home"), ("Статус", "pulse"), ("Настройки", "sliders"))):
            btn = QToolButton()
            btn.setObjectName("navTab")
            btn.setText(label)
            btn.setIcon(icon(icon_name, P.text2))
            btn.setIconSize(QSize(23, 23))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setCheckable(True)
            btn.setFixedSize(126, 58)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=idx: self._switch_page(i))
            self.nav_group.addButton(btn, idx)
            self._nav_buttons.append((btn, icon_name))
            lay.addWidget(btn)

        right = QHBoxLayout()
        right.setSpacing(0)
        right.addStretch(1)
        ver = QLabel(f'<a href="{GITHUB_URL}" style="color:{P.muted}; text-decoration:none">v{__version__} · GitHub</a>')
        ver.setOpenExternalLinks(True)
        ver.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        ver.setObjectName("brandFoot")
        right.addWidget(ver)
        lay.addLayout(right, 1)
        return dock

    # ------------------------------------------------------------------
    # Navigation and connection chrome
    # ------------------------------------------------------------------
    def _on_diagnostics_button(self, checked: bool) -> None:
        self._switch_page(3 if checked else 0)

    def _switch_page(self, index: int) -> None:
        if index < 0 or index >= self.pages.count():
            return
        self.pages.setCurrentIndex(index)
        if index < len(self._nav_buttons):
            self.nav_group.button(index).setChecked(True)
        else:
            self.nav_group.setExclusive(False)
            for btn, _ in self._nav_buttons:
                btn.setChecked(False)
            self.nav_group.setExclusive(True)
        for i, (btn, icon_name) in enumerate(self._nav_buttons):
            btn.setIcon(icon(icon_name, P.accent if i == index else P.text2))
        self.diagnostics_button.setChecked(index == 3)
        self.diagnostics_button.setIcon(icon("pulse", P.accent if index == 3 else P.text))
        if index == 3:
            bar = self.diagnostics.log_view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _set_connect_button(self, text: str, kind: str, icon_name: str | None = None) -> None:
        self.connect_button.setText(text)
        if self.connect_button.objectName() != kind:
            self.connect_button.setObjectName(kind)
            repolish(self.connect_button)
        if icon_name is not None:
            color = P.accent_text if kind == "primary" else P.text
            self.connect_button.setIcon(icon(icon_name, color))
            self.connect_button.setIconSize(QSize(16, 16))

    def _update_connection_ui(self) -> None:
        now = time.time()
        age = now - self._last_data_wall if self._last_data_wall else None
        if self._demo_active:
            cells = self._settings_obj.cell_count if self._settings_obj is not None else 17
            self.device_name_label.setText(DEMO_MODEL.device_name)
            self.device_sub_label.setText(f"Демо-режим · синтетические данные · JK02_32S · {cells}S")
            self.connection_pill.set("ДЕМО", "warn")
            self.connection_pill.setToolTip("Синтетические данные для предпросмотра интерфейса; не ваша батарея.")
            self.device_icon.setPixmap(icon("bluetooth", P.amber).pixmap(20, 20))
            self._set_connect_button("Выйти из демо", "secondary", "x")
            return

        if self._state == "connected":
            self.device_name_label.setText(self._active_name or "BMS")
            if self._device_info is not None:
                info = self._device_info
                bits = [info.model or "JK BMS", f"SW {info.software_version or '—'}"]
                if self._settings_obj is not None:
                    bits.append(f"{self._settings_obj.cell_count}S")
                bits.append("наработка " + fmt_uptime(info.uptime_seconds))
                self.device_sub_label.setText("  ·  ".join(bits))
            else:
                self.device_sub_label.setText("Обмен по Bluetooth LE…")
            if age is not None and age > 5.0:
                self.connection_pill.set(f"Нет новых данных {int(age)} с", "warn")
            elif self._last_data_wall:
                self.connection_pill.set("BLE подключено", "ok")
            else:
                self.connection_pill.set("Ожидание данных", "blue")
            self.device_icon.setPixmap(icon("bluetooth", P.accent).pixmap(20, 20))
            self._set_connect_button("Отключить", "secondary", "x")
        elif self._state == "connecting":
            self.device_name_label.setText(self._active_name or "BMS")
            self.device_sub_label.setText("Подключение по Bluetooth LE…")
            self.connection_pill.set("Подключение…", "blue")
            self.device_icon.setPixmap(icon("bluetooth", P.blue).pixmap(20, 20))
            self._set_connect_button("Отмена", "secondary", "x")
        elif self._state == "reconnecting":
            self.device_name_label.setText(self._active_name or "BMS")
            self.device_sub_label.setText("Связь потеряна · переподключение…")
            self.connection_pill.set("Переподключение…", "warn")
            self.device_icon.setPixmap(icon("bluetooth", P.amber).pixmap(20, 20))
            self._set_connect_button("Отмена", "secondary", "x")
        elif self._state == "error":
            self.device_name_label.setText("Нет связи с BMS")
            self.device_sub_label.setText((self._detail or "Не удалось подключиться")[:120])
            self.connection_pill.set("Ошибка", "danger")
            self.device_icon.setPixmap(icon("bluetooth", P.danger).pixmap(20, 20))
            self._set_connect_button("Найти BMS", "primary", "search")
        else:
            self.device_name_label.setText("BMS не подключена")
            self.device_sub_label.setText("Включите BMS и нажмите «Найти BMS»")
            self.connection_pill.set("Не подключено", "neutral")
            self.device_icon.setPixmap(icon("bluetooth", P.muted).pixmap(20, 20))
            self._set_connect_button("Найти BMS", "primary", "search")

    # ------------------------------------------------------------------
    # BLE + OTA signal wiring
    # ------------------------------------------------------------------
    def _connect_service(self) -> None:
        self.service.stateChanged.connect(self._on_state_changed)
        self.service.deviceInfo.connect(self._on_device_info)
        self.service.settings.connect(self._on_settings)
        self.service.cellInfo.connect(self._on_cell_info)
        self.service.log.connect(self._on_log)
        self.service.statsUpdated.connect(self._on_stats)
        self.service.rssiChanged.connect(self._on_rssi)
        self.ota.stateChanged.connect(self._on_ota_state)
        self.ota.updateAvailable.connect(self._on_ota_available)
        self.ota.upToDate.connect(self._on_ota_up_to_date)
        self.ota.checkFailed.connect(self._on_ota_failed)
        self.ota.ready.connect(self._on_ota_ready)

    def _on_state_changed(self, state: str, detail: str) -> None:
        if self._demo_active:
            return
        self._state = state
        self._detail = detail
        if state == "error":
            if self._last_data_wall:
                self.home_page.set_stale(True, time.time() - self._last_data_wall)
            if not self._last_data_wall:
                self._switch_page(0)
            if detail and detail != self._error_shown_for_detail:
                self._error_shown_for_detail = detail
                QTimer.singleShot(0, lambda d=detail: self._show_connect_error(d))
        elif state == "disconnected":
            if self._manual_disconnect:
                self._manual_disconnect = False
                self._clear_session_data(show_onboarding=True)
            self.diagnostics.tile_ble.set("—", "не подключено")
        elif state == "connected":
            self._error_shown_for_detail = ""
            self.diagnostics._address = self._active_address
            self.diagnostics._name = self._active_name
            self.diagnostics._update_ble_tile()
        self._update_connection_ui()

    def _show_connect_error(self, detail: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Не удалось подключиться")
        box.setText("Bluetooth-соединение с BMS не установлено.")
        box.setInformativeText(detail + "\n\nСовет: закройте официальное приложение на телефоне — BMS обычно держит "
                                         "только одно BLE-подключение.")
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    def _on_device_info(self, info) -> None:
        if self._demo_active:
            return
        self._device_info = info
        self.diagnostics.set_device(info)
        self.home_page.set_device_info(info)
        self.status_page.set_device_info(info)
        if self._protocol_mode == "auto" and info.layout_hint is not None:
            self.diagnostics.set_protocol(info.layout_hint.value, "определён по версии ПО")
        self._update_connection_ui()

    def _on_settings(self, data) -> None:
        if self._demo_active:
            return
        self._settings_obj = data
        self.settings_page.set_settings(data)
        self.home_page.set_settings(data)
        self.status_page.set_settings(data)
        self.diagnostics.set_protocol(data.layout.value, "активная раскладка")
        self._update_connection_ui()

    def _on_cell_info(self, info) -> None:
        if self._demo_active:
            return
        self._accept_cell_info(info)

    def _accept_cell_info(self, info) -> None:
        self._cell_info = info
        self._last_data_wall = time.time()
        self._stale = False
        self._history.append({"t": info.received_at, "voltage": info.pack_voltage,
                              "current": info.current, "soc": info.soc})
        if len(self._history) > 300:
            self._history = self._history[-300:]
        self.home_page.set_history(self._history)
        self.home_page.set_cell_info(info)
        self.status_page.set_cell_info(info)
        if self._state == "connected":
            self.diagnostics.set_protocol(info.layout.value, "активная раскладка")
        self._update_connection_ui()

    def _on_stats(self, stats: dict) -> None:
        if self._demo_active:
            return
        self._stats = dict(stats)
        self.diagnostics.set_stats(stats)

    def _on_rssi(self, rssi: int) -> None:
        if self._demo_active:
            return
        self._rssi = int(rssi)
        self.diagnostics.set_rssi(rssi)

    def _on_log(self, level: str, text: str) -> None:
        if self._demo_active:
            return
        stamp = time.time()
        self._logs.append({"time": stamp, "level": level, "text": text})
        if len(self._logs) > 4000:
            self._logs = self._logs[-4000:]
        self.diagnostics.append_log(level, text, stamp)

    def _on_tick(self) -> None:
        if self._demo_active:
            self._update_connection_ui()
            return
        if self._last_data_wall:
            age = time.time() - self._last_data_wall
            stale = age > 4.5
            if stale:
                self.home_page.set_stale(True, age)
            elif self._stale:
                self.home_page.set_stale(False, 0.0)
            self._stale = stale
        self._update_connection_ui()

    # ------------------------------------------------------------------
    # User actions
    # ------------------------------------------------------------------
    def _on_connect_button(self) -> None:
        if self._demo_active:
            self.exit_demo()
            return
        if self._state in ("connected", "connecting", "reconnecting"):
            self._manual_disconnect = True
            self.service.disconnect_device()
        else:
            self.open_scan_dialog()

    def open_scan_dialog(self) -> None:
        if self._demo_active:
            return
        if self._scan_dialog is None:
            self._scan_dialog = ScanDialog(self.service, self.settings, self)
            self._scan_dialog.connectRequested.connect(self._begin_connect)
        if self._state in ("connected", "connecting", "reconnecting"):
            self.service.disconnect_device()
            self._manual_disconnect = False
            self._state = "disconnected"
            self._update_connection_ui()
        self._scan_dialog.start_scan()
        self._scan_dialog.show()
        self._scan_dialog.raise_()
        self._scan_dialog.activateWindow()

    def _connect_last(self) -> None:
        if self._last_address:
            self._begin_connect(self._last_address, self._last_name or self._last_address)

    def _auto_connect(self) -> None:
        if not self._demo_active and self._state == "disconnected" and self._last_address:
            self._begin_connect(self._last_address, self._last_name or self._last_address)

    def _begin_connect(self, address: str, name: str) -> None:
        if self._demo_active:
            self.exit_demo()
        self._clear_session_data(show_onboarding=True)
        self._active_address = address
        self._active_name = name or address
        self._last_address = address
        self._last_name = self._active_name
        self.settings.setValue("last_address", address)
        self.settings.setValue("last_name", self._active_name)
        self.home_page.set_last_device(self._active_name, self._last_address)
        self._state = "connecting"
        self._detail = f"Подключение к {self._active_name}…"
        self._manual_disconnect = False
        self._error_shown_for_detail = ""
        self._rssi = None
        self._switch_page(0)
        self.diagnostics.reset_session(address, self._active_name)
        self.diagnostics.append_log("info", f"Подключение к {self._active_name} [{address}] · раскладка: {self._protocol_mode}.")
        self._update_connection_ui()
        self.service.connect_device(address, self._active_name, self._protocol_mode)

    def _clear_session_data(self, show_onboarding: bool) -> None:
        self._cell_info = None
        self._settings_obj = None
        self._device_info = None
        self._history = []
        self._stats = {}
        self._last_data_wall = 0.0
        self._stale = False
        self._rssi = None
        self.home_page.reset()
        self.status_page.reset()
        self.settings_page.show_empty()
        self.diagnostics.reset_session("", "")
        self.diagnostics.set_protocol("—", "раскладка не определена")
        self.diagnostics.tile_frames.set("0", "0 ошибок CRC · 0 ACK")
        self.diagnostics.tile_device.set("—", "модель и версия ПО —")

    def _on_refresh_clicked(self) -> None:
        if self._demo_active:
            return
        if self._state == "connected":
            self.service.request_refresh()
            self.diagnostics.append_log("info", "Запрошено повторное чтение сведений (0x97) и настроек (0x96).")
        else:
            self.diagnostics.append_log("warn", "Повторный запрос пропущен: нет активного BLE-подключения.")

    def _clear_log(self) -> None:
        self._logs.clear()
        self.diagnostics.clear_log()

    # ------------------------------------------------------------------
    # Settings / protocol / raw logging
    # ------------------------------------------------------------------
    def _on_protocol_mode_changed(self, mode: str) -> None:
        if mode not in VALID_PROTOCOL_MODES:
            return
        self._protocol_mode = mode
        self.settings.setValue("protocol_mode", mode)
        self.service.set_protocol_mode(mode)
        self.diagnostics.append_log("info", f"Пользователь выбрал раскладку: {mode}.")
        if self._state != "connected" and not self._demo_active:
            self.diagnostics.set_protocol("—" if mode == "auto" else mode, "будет применена при подключении")

    def _on_raw_logging_changed(self, enabled: bool) -> None:
        self._raw_logging = bool(enabled)
        self.settings.setValue("raw_logging", self._raw_logging)
        self.service.set_raw_logging(self._raw_logging)

    def _on_auto_check_changed(self, enabled: bool) -> None:
        self._auto_update_check = bool(enabled)
        self.settings.setValue("auto_update_check", self._auto_update_check)
        if enabled and self.ota.state in ("idle", "up_to_date", "error"):
            self.ota.check_for_updates()

    # ------------------------------------------------------------------
    # OTA
    # ------------------------------------------------------------------
    def _maybe_auto_check_updates(self) -> None:
        if not self._auto_update_check:
            return
        if self._demo_active:
            return
        if self.ota.state in ("idle", "up_to_date", "error"):
            self.ota.check_for_updates()

    def open_updates(self) -> None:
        self.update_dialog.open_and_check(True)
        self.update_dialog.raise_()
        self.update_dialog.activateWindow()

    def _refresh_update_button(self) -> None:
        state = self.ota.state
        info = self.ota.info
        if state == "available" and info is not None:
            text, kind = f"Доступно {info.manifest.version}", "primary"
        elif state == "ready":
            text, kind = "Установить обновление", "primary"
        elif state in ("checking", "downloading", "extracting"):
            text, kind = "Обновления…", "secondary"
        else:
            text, kind = "Обновления", "secondary"
        if self.update_button.objectName() != kind:
            self.update_button.setObjectName(kind)
            repolish(self.update_button)
        self.update_button.setText(text)
        self.update_button.setIcon(icon("download" if kind == "primary" else "refresh" if state in ("checking", "downloading", "extracting") else "download",
                                        P.accent_text if kind == "primary" else P.text))
        self.update_button.setEnabled(state not in ("downloading", "extracting", "installing"))

    def _on_ota_state(self, state: str, message: str) -> None:
        self.settings_page.set_update_status(message)
        self._refresh_update_button()
        if state == "error":
            self.diagnostics.append_log("warn", "OTA: " + (self.ota.last_error or message))

    def _on_ota_available(self, info) -> None:
        if info is None:
            return
        self.diagnostics.append_log("info", f"OTA: доступна версия {info.manifest.version}.")
        self._refresh_update_button()

    def _on_ota_up_to_date(self, info) -> None:
        self._refresh_update_button()

    def _on_ota_failed(self, message: str) -> None:
        self._refresh_update_button()

    def _on_ota_ready(self, info) -> None:
        if info is not None:
            self.diagnostics.append_log("info", f"OTA: обновление {info.manifest.version} загружено и проверено SHA-256.")
        self._refresh_update_button()

    def _install_update_and_close(self) -> None:
        self._update_exit = True
        QTimer.singleShot(80, self._close_now)

    def _close_now(self) -> None:
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    # ------------------------------------------------------------------
    # Demo mode
    # ------------------------------------------------------------------
    def enter_demo(self) -> None:
        if self._demo_active:
            return
        if self._demo_source is not None:
            self._demo_source.stop()
            self._demo_source.deleteLater()
            self._demo_source = None
        if self._state in ("connected", "connecting", "reconnecting"):
            self.service.disconnect_device()
        self._manual_disconnect = False
        self._demo_active = True
        self._state = "disconnected"
        self._detail = ""
        self._clear_session_data(show_onboarding=False)
        self._switch_page(0)
        self._active_address = ""
        self._active_name = "JKBMS-DEMO-16S"
        self._rssi = None
        self._stats = {}
        self.diagnostics.reset_session("", "")
        self.diagnostics.set_device(DEMO_MODEL)
        self.diagnostics.set_protocol("JK02_32S", "демо-раскладка")
        self.diagnostics.tile_ble.set("—", "демо-режим · без Bluetooth")
        self.diagnostics.tile_frames.set("—", "синтетические данные, без BLE-кадров")
        self.diagnostics.append_log("warn", "Включён демо-режим: синтетические данные, не ваша батарея.")
        seeds = initial_history(72)
        self._device_info = DEMO_MODEL
        self._settings_obj = make_demo_settings()
        last = seeds[-1]
        self._history = history_samples(seeds)
        self._cell_info = last
        self._last_data_wall = time.time()
        self.home_page.set_demo(True)
        self.home_page.set_settings(self._settings_obj)
        self.home_page.set_device_info(DEMO_MODEL)
        self.home_page.set_history(self._history)
        self.home_page.set_cell_info(last)
        self.status_page.set_settings(self._settings_obj)
        self.status_page.set_device_info(DEMO_MODEL)
        self.status_page.set_cell_info(last)
        self.settings_page.set_settings(self._settings_obj)
        self._demo_source = DemoSource(self)
        self._demo_source.cell.connect(self._on_demo_cell)
        self._demo_source.start()
        self._update_connection_ui()

    def _on_demo_cell(self, info) -> None:
        if not self._demo_active:
            return
        self._accept_cell_info(info)
        self._update_connection_ui()

    def exit_demo(self) -> None:
        if not self._demo_active:
            return
        if self._demo_source is not None:
            self._demo_source.stop()
            self._demo_source.deleteLater()
            self._demo_source = None
        self._demo_active = False
        self._clear_session_data(show_onboarding=True)
        self._state = "disconnected"
        self._detail = ""
        self._active_address = ""
        self._active_name = ""
        self.diagnostics.append_log("info", "Демо-режим выключен.")
        self._switch_page(0)
        self._update_connection_ui()

    # ------------------------------------------------------------------
    # Diagnostics export / close
    # ------------------------------------------------------------------
    def _build_diagnostics_payload(self) -> dict:
        protocol = self._cell_info.layout.value if self._cell_info else (
            self._settings_obj.layout.value if self._settings_obj else "—")
        return {
            "schema": "jkbms-monitor-diagnostics/v2",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "app_version": __version__,
            "mode": "demo" if self._demo_active else "ble",
            "note": "Passwords and user data fields are intentionally not included. Raw hex logs, when enabled, are redacted.",
            "connection": {
                "address": "" if self._demo_active else self._active_address,
                "name": "" if self._demo_active else self._active_name,
                "state": "demo" if self._demo_active else self._state,
                "protocol_mode": self._protocol_mode,
                "protocol": protocol,
                "rssi_dbm": self._rssi,
                "stats": self._stats,
            },
            "capacity_semantics": {
                "configured_capacity_ah": self._settings_obj.nominal_capacity if self._settings_obj else None,
                "bms_estimated_full_charge_ah": self._cell_info.full_charge_capacity if self._cell_info else None,
                "remaining_ah": self._cell_info.remaining_capacity if self._cell_info else None,
                "soh_percent": self._cell_info.soh if self._cell_info else None,
            },
            "device_info": ({
                "model": self._device_info.model,
                "hardware_version": self._device_info.hardware_version,
                "software_version": self._device_info.software_version,
                "uptime_seconds": self._device_info.uptime_seconds,
                "power_on_count": self._device_info.power_on_count,
                "device_name": self._device_info.device_name,
                "manufacturing_date": self._device_info.manufacturing_date,
                "serial_number": self._device_info.serial_number,
                "layout_hint": self._device_info.layout_hint.value if self._device_info.layout_hint else None,
            } if self._device_info else None),
            "cell_info": asdict(self._cell_info) if self._cell_info else None,
            "settings": asdict(self._settings_obj) if self._settings_obj else None,
            "history": list(self._history),
            "ota": {"state": self.ota.state, "message": self.ota.message,
                    "current_version": self.ota.current_version,
                    "available_version": self.ota.info.manifest.version if self.ota.info else None},
            "log": list(self._logs),
        }

    def _save_diagnostics(self) -> None:
        default_dir = str(self.settings.value("export_dir", str(Path.home() / "Documents")) or Path.home() / "Documents")
        default_name = f"jkbms_diagnostics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить диагностику", str(Path(default_dir) / default_name), "JSON (*.json)"
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            Path(path).write_text(json.dumps(self._build_diagnostics_payload(), ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "Не удалось сохранить отчёт", str(exc))
            return
        self.settings.setValue("export_dir", str(Path(path).parent))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Отчёт сохранён")
        box.setText("Диагностика сохранена.")
        box.setInformativeText(str(path))
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.settings.setValue("geometry", self.saveGeometry())
        if self._demo_source is not None:
            self._demo_source.stop()
        self.service.shutdown()
        super().closeEvent(event)
