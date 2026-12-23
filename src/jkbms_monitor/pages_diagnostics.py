"""Diagnostics page: protocol info, session journal and diagnostics report export."""
from __future__ import annotations

import html
import time
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTextEdit,
    QVBoxLayout, QWidget,
)

from .icons import icon
from .protocol import DeviceInfo
from .theme import P
from .widgets import Card, HLine, PageColumn, fnum, make_scroll


class InfoTile(Card):
    def __init__(self, caption: str, value: str = "—", sub: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=15, spacing=3)
        self.caption = QLabel(caption)
        self.caption.setObjectName("eyebrow")
        self.value_label = QLabel(value)
        self.value_label.setStyleSheet("color: #F1F7FC; font-size: 18px; font-weight: 650;")
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.value_label.setWordWrap(True)
        self.sub_label = QLabel(sub)
        self.sub_label.setObjectName("cardSubtitle")
        self.sub_label.setWordWrap(True)
        self.vbox.addWidget(self.caption)
        self.vbox.addWidget(self.value_label)
        self.vbox.addWidget(self.sub_label)

    def set(self, value: str, sub: str | None = None) -> None:
        self.value_label.setText(value)
        if sub is not None:
            self.sub_label.setText(sub)


class DiagnosticsPage(QWidget):
    refreshRequested = Signal()
    saveRequested = Signal()
    clearRequested = Signal()
    protocolModeChanged = Signal(str)
    rawLoggingChanged = Signal(bool)

    LEVEL_COLORS = {"info": "#BFD5E8", "debug": "#6B869C", "warn": "#FFBF62", "error": "#FF8190"}

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._address = ""
        self._name = ""
        self._rssi: int | None = None
        self._stats: dict = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        col = PageColumn(max_width=1230, top=2, bottom=14)
        head = QHBoxLayout()
        title = QLabel("Диагностика")
        title.setStyleSheet("font-size: 28px; font-weight: 700; color: #F5FAFD;")
        sub = QLabel("BLE-соединение, кадры протокола и журнал сеанса")
        sub.setObjectName("pageSubtitle")
        head.addWidget(title)
        head.addSpacing(12)
        head.addWidget(sub)
        head.addStretch(1)
        col.vbox.addLayout(head)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tile_protocol = InfoTile("ПРОТОКОЛ", "—", "раскладка не определена")
        self.tile_frames = InfoTile("КАДРЫ", "0", "0 ошибок CRC · 0 ACK")
        self.tile_device = InfoTile("УСТРОЙСТВО BMS", "—", "модель и версия ПО —")
        self.tile_ble = InfoTile("BLE-АДРЕС", "—", "не подключено")
        for t in (self.tile_protocol, self.tile_frames, self.tile_device, self.tile_ble):
            tiles.addWidget(t, 1)
        col.vbox.addLayout(tiles)

        controls = Card(padding=13, spacing=6)
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = QLabel("Раскладка кадров")
        lab.setObjectName("settingLabel")
        row.addWidget(lab)
        self.protocol_combo = QComboBox()
        self.protocol_combo.addItem("Авто (по версии ПО)", "auto")
        self.protocol_combo.addItem("JK02_32S · новые", "JK02_32S")
        self.protocol_combo.addItem("JK02_24S · старые", "JK02_24S")
        self.protocol_combo.setMinimumWidth(178)
        self.protocol_combo.currentIndexChanged.connect(self._emit_protocol)
        row.addWidget(self.protocol_combo)
        row.addSpacing(4)
        self.raw_check = QCheckBox("HEX кадров")
        self.raw_check.setToolTip("Показывать hex сырых кадров в журнале. Пароли и пользовательские поля затираются нулями.")
        self.raw_check.toggled.connect(self.rawLoggingChanged.emit)
        row.addWidget(self.raw_check)
        row.addStretch(1)
        self.refresh_button = QPushButton("Запросить")
        self.refresh_button.setObjectName("secondary")
        self.refresh_button.setIcon(icon("refresh", P.text))
        self.refresh_button.setIconSize(QSize(15, 15))
        self.refresh_button.setToolTip("Повторно запросить сведения об устройстве и настройки (0x97, 0x96)")
        self.refresh_button.clicked.connect(self.refreshRequested.emit)
        row.addWidget(self.refresh_button)
        self.copy_button = QPushButton("Копировать")
        self.copy_button.setObjectName("secondary")
        self.copy_button.setIcon(icon("copy", P.text))
        self.copy_button.setIconSize(QSize(15, 15))
        self.copy_button.clicked.connect(self._copy_log)
        row.addWidget(self.copy_button)
        self.save_button = QPushButton("Сохранить отчёт")
        self.save_button.setObjectName("primary")
        self.save_button.setIcon(icon("download", P.accent_text))
        self.save_button.setIconSize(QSize(15, 15))
        self.save_button.clicked.connect(self.saveRequested.emit)
        row.addWidget(self.save_button)
        controls.vbox.addLayout(row)
        hint = QLabel("Смена раскладки действует сразу и перезапрашивает кадры. «Авто» выбирает JK02_32S для ПО 11+, "
                      "JK02_24S для 6–10; для сомнительных прошивок выберите раскладку вручную.")
        hint.setObjectName("cardSubtitle")
        hint.setWordWrap(True)
        controls.vbox.addWidget(hint)
        col.vbox.addWidget(controls)

        log_head = QHBoxLayout()
        lt = QLabel("Журнал сеанса")
        lt.setObjectName("cardTitle")
        log_head.addWidget(lt)
        self.log_meta = QLabel("подключения · GATT · CRC · подтверждения команд")
        self.log_meta.setObjectName("cardSubtitle")
        log_head.addWidget(self.log_meta)
        log_head.addStretch(1)
        self.clear_button = QPushButton("Очистить")
        self.clear_button.setObjectName("quiet")
        self.clear_button.clicked.connect(self.clearRequested.emit)
        log_head.addWidget(self.clear_button)
        col.vbox.addLayout(log_head)

        self.log_view = QTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.log_view.document().setMaximumBlockCount(2500)
        self.log_view.setMinimumHeight(280)
        self.log_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        col.vbox.addWidget(self.log_view, 1)
        col.vbox.addStretch(0)
        self._scroll = make_scroll(col)
        # Let the log pane grow inside the scroll canvas but remain bounded.
        self.log_view.setMaximumHeight(520)
        root.addWidget(self._scroll, 1)

    def _emit_protocol(self, index: int) -> None:
        self.protocolModeChanged.emit(str(self.protocol_combo.itemData(index)))

    def set_protocol_mode(self, mode: str) -> None:
        idx = self.protocol_combo.findData(mode)
        if idx >= 0:
            self.protocol_combo.blockSignals(True)
            self.protocol_combo.setCurrentIndex(idx)
            self.protocol_combo.blockSignals(False)

    def set_raw_logging(self, enabled: bool) -> None:
        self.raw_check.blockSignals(True)
        self.raw_check.setChecked(enabled)
        self.raw_check.blockSignals(False)

    def reset_session(self, address: str, name: str) -> None:
        self._address = address or ""
        self._name = name or ""
        self._rssi = None
        self._stats = {}
        self.tile_protocol.set("—", "раскладка не определена")
        self.tile_frames.set("0", "0 ошибок CRC · 0 ACK")
        self.tile_device.set("—", "модель и версия ПО —")
        self._update_ble_tile()

    def set_protocol(self, protocol: str, detail: str = "активная раскладка") -> None:
        self.tile_protocol.set(protocol or "—", detail)

    def set_device(self, info: DeviceInfo) -> None:
        self.tile_device.set(info.model or "—",
                             f"SW {info.software_version or '—'} · HW {info.hardware_version or '—'}")
        self.tile_device.setToolTip(f"{info.model} · {info.device_name}")

    def set_stats(self, stats: dict) -> None:
        self._stats = dict(stats)
        self.tile_frames.set(str(stats.get("frames_ok", 0)),
                             f"{stats.get('frames_bad', 0)} ошибок CRC · {stats.get('acks_ok', 0)} ACK")
        if stats.get("protocol"):
            self.set_protocol(str(stats["protocol"]))

    def set_rssi(self, rssi: int) -> None:
        self._rssi = int(rssi)
        self._update_ble_tile()

    def _update_ble_tile(self) -> None:
        if not self._address:
            self.tile_ble.set("—", "не подключено")
            return
        short_addr = self._address if len(self._address) <= 22 else self._address[:19] + "…"
        self.tile_ble.set(short_addr, (f"{self._name} · RSSI {self._rssi} дБм" if self._rssi is not None
                                       else f"{self._name or 'BLE-устройство'} · RSSI —"))
        self.tile_ble.setToolTip(f"{self._name}\n{self._address}")

    def append_log(self, level: str, text: str, timestamp: float | None = None) -> None:
        stamp = datetime.fromtimestamp(time.time() if timestamp is None else timestamp).strftime("%H:%M:%S")
        level = level.lower()
        color = self.LEVEL_COLORS.get(level, self.LEVEL_COLORS["info"])
        tag = {"info": "INFO", "debug": "DEBUG", "warn": "WARN", "error": "ERROR"}.get(level, level.upper())
        safe = html.escape(text).replace("\n", "<br>")
        self.log_view.append(
            f'<span style="color:#5D7B94">{stamp}</span> '
            f'<span style="color:{color}; font-weight:600">{tag:5}</span> '
            f'<span style="color:{color}">{safe}</span>'
        )
        bar = self.log_view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def clear_log(self) -> None:
        self.log_view.clear()

    def _copy_log(self) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.log_view.toPlainText())
        self.copy_button.setText("Скопировано")
        QTimer.singleShot(1500, lambda: self.copy_button.setText("Копировать"))
