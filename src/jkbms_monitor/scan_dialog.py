"""BLE device picker dialog."""
from __future__ import annotations

from PySide6.QtCore import QSize, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .icons import icon
from .theme import P
from .widgets import IconBadge, Pill


class ScanDialog(QDialog):
    connectRequested = Signal(str, str)

    def __init__(self, service, settings: QSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.settings = settings
        self._devices: list[dict] = []
        self._scanning = False
        self.setObjectName("scanDialog")
        self.setWindowTitle("Поиск JK BMS")
        self.setModal(True)
        self.resize(760, 640)
        self.setMinimumWidth(680)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(14)
        badge = IconBadge("bluetooth", P.accent, P.accent_dark, 52, 26)
        head.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title = QLabel("Найти BMS по Bluetooth")
        title.setStyleSheet("font-size: 23px; font-weight: 700; color: #F3F9FE;")
        desc = QLabel("Включите BMS и закройте официальное приложение на телефоне: JK обычно принимает "
                      "только одно BLE-подключение. Поиск занимает около 7 секунд.")
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {P.text2};")
        title_col.addWidget(title)
        title_col.addWidget(desc)
        head.addLayout(title_col, 1)
        root.addLayout(head)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        root.addWidget(self.progress)
        status_row = QHBoxLayout()
        self.status_label = QLabel("Нажмите «Обновить», чтобы начать поиск.")
        self.status_label.setStyleSheet(f"font-size: 12px; color: {P.text2};")
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label, 1)
        self.count_hint = QLabel("")
        self.count_hint.setStyleSheet(f"font-size: 11px; color: {P.muted};")
        status_row.addWidget(self.count_hint, 0, Qt.AlignmentFlag.AlignRight)
        root.addLayout(status_row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["УСТРОЙСТВО", "ТИП", "АДРЕС", "СИГНАЛ"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(QTreeWidget.SelectionBehavior.SelectRows)
        self.tree.setMinimumHeight(260)
        self.tree.setIconSize(QSize(18, 18))
        head_item = self.tree.header()
        head_item.setStretchLastSection(False)
        head_item.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        head_item.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        head_item.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        head_item.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tree.setColumnWidth(1, 140)
        self.tree.setColumnWidth(2, 170)
        self.tree.setColumnWidth(3, 72)
        self.tree.currentItemChanged.connect(self._on_selection_changed)
        self.tree.itemDoubleClicked.connect(lambda *_: self._connect_selected())
        root.addWidget(self.tree, 1)

        self.selection_label = QLabel("Выберите устройство в списке или введите адрес вручную.")
        self.selection_label.setStyleSheet(f"font-size: 11px; color: {P.muted};")
        self.selection_label.setWordWrap(True)
        root.addWidget(self.selection_label)

        manual = QFrame()
        manual.setObjectName("insetCard")
        manual_lay = QHBoxLayout(manual)
        manual_lay.setContentsMargins(12, 9, 9, 9)
        manual_lay.setSpacing(8)
        ml = QLabel("Ввести адрес вручную")
        ml.setObjectName("settingLabel")
        manual_lay.addWidget(ml)
        self.manual_edit = QLineEdit()
        self.manual_edit.setPlaceholderText("AA:BB:CC:DD:EE:FF или UUID")
        self.manual_edit.setClearButtonEnabled(True)
        self.manual_edit.textChanged.connect(self._update_buttons)
        self.manual_edit.returnPressed.connect(self._connect_manual)
        manual_lay.addWidget(self.manual_edit, 1)
        self.manual_button = QPushButton("Подключиться")
        self.manual_button.setObjectName("secondary")
        self.manual_button.clicked.connect(self._connect_manual)
        manual_lay.addWidget(self.manual_button)
        root.addWidget(manual)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.auto_check = QCheckBox("Подключаться к последнему BMS при запуске")
        self.auto_check.setChecked(bool(settings.value("auto_connect", False, type=bool)))
        self.auto_check.toggled.connect(
            lambda checked: self.settings.setValue("auto_connect", bool(checked))
        )
        footer.addWidget(self.auto_check)
        footer.addStretch(1)
        self.refresh_button = QPushButton("Обновить")
        self.refresh_button.setObjectName("secondary")
        self.refresh_button.setIcon(icon("refresh", P.text))
        self.refresh_button.setIconSize(QSize(15, 15))
        self.refresh_button.clicked.connect(self.start_scan)
        footer.addWidget(self.refresh_button)
        cancel = QPushButton("Отмена")
        cancel.setObjectName("quiet")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.connect_button = QPushButton("Подключиться")
        self.connect_button.setObjectName("primary")
        self.connect_button.setIcon(icon("arrow", P.accent_text))
        self.connect_button.setIconSize(QSize(15, 15))
        self.connect_button.clicked.connect(self._connect_selected)
        footer.addWidget(self.connect_button)
        root.addLayout(footer)

        self.service.scanStarted.connect(self._on_scan_started)
        self.service.scanFinished.connect(self._on_scan_finished)
        self.service.devicesUpdated.connect(self._on_devices)
        self.service.log.connect(self._on_service_log)
        self._update_buttons()

    # ------------------------------------------------------------------
    def start_scan(self) -> None:
        self._prepare_scan_ui()
        self.service.start_scan()

    def _prepare_scan_ui(self) -> None:
        self._scanning = True
        self._devices = []
        self.tree.clear()
        self.selection_label.setText("Идёт поиск BLE-устройств рядом с ПК…")
        self.count_hint.setText("")
        self.status_label.setText("Идёт поиск… Убедитесь, что BMS включена и не подключена к телефону.")
        self.progress.setRange(0, 0)
        self.refresh_button.setEnabled(False)
        self.connect_button.setEnabled(False)
        self.manual_button.setEnabled(False)

    def _on_scan_started(self) -> None:
        if not self._scanning:
            self._prepare_scan_ui()

    def _on_scan_finished(self) -> None:
        self._scanning = False
        self.refresh_button.setEnabled(True)
        self.manual_button.setEnabled(True)
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
        if not self._devices:
            self.status_label.setText("Устройства не найдены. Проверьте питание BMS, подойдите ближе и нажмите «Обновить».")
            if not self.tree.topLevelItemCount():
                placeholder = QTreeWidgetItem(["Устройства не найдены", "", "", ""])
                placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
                placeholder.setForeground(0, QColor(P.muted))
                self.tree.addTopLevelItem(placeholder)
        self._update_buttons()

    def _on_devices(self, devices: list) -> None:
        self._devices = list(devices or [])
        self.tree.clear()
        for d in self._devices:
            candidate = bool(d.get("candidate"))
            item = QTreeWidgetItem([
                str(d.get("name") or "Без имени"),
                "JK BMS · вероятно" if candidate else "BLE",
                str(d.get("address") or ""),
                f"{int(d.get('rssi', -127))} дБм",
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, d)
            item.setIcon(0, icon("bluetooth", P.accent if candidate else P.muted))
            f = item.font(0)
            f.setBold(candidate)
            item.setFont(0, f)
            item.setForeground(0, QColor(P.accent if candidate else P.text))
            item.setForeground(1, QColor(P.accent if candidate else P.muted))
            item.setForeground(2, QColor(P.text2))
            item.setForeground(3, QColor(P.text2))
            uuids = ", ".join(d.get("service_uuids") or [])
            item.setToolTip(0, f"{d.get('name')}\n{d.get('address')}\nСервисы: {uuids or 'не объявлены'}")
            self.tree.addTopLevelItem(item)
        candidates = sum(1 for d in self._devices if d.get("candidate"))
        self.count_hint.setText(f"похожих на JK: {candidates} из {len(self._devices)}")
        if self._devices:
            self.status_label.setText("Поиск завершён. Сначала показаны устройства, похожие на JK BMS.")
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            # Preselect the first candidate; otherwise leave the user to choose.
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                d = item.data(0, Qt.ItemDataRole.UserRole)
                if d and d.get("candidate"):
                    self.tree.setCurrentItem(item)
                    break
        self._update_buttons()

    def _on_service_log(self, level: str, text: str) -> None:
        if self._scanning and level == "error":
            self.status_label.setText(text)
            self.count_hint.setText("")

    def _on_selection_changed(self, *_args) -> None:
        d = self._selected_device()
        if d is None:
            self.selection_label.setText("Выберите устройство в списке или введите адрес вручную.")
        else:
            self.selection_label.setText(
                f"Выбрано: {d.get('name')}  ·  {d.get('address')}  ·  {d.get('rssi')} дБм"
            )
        self._update_buttons()

    def _selected_device(self) -> dict | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        return data if isinstance(data, dict) else None

    def _update_buttons(self) -> None:
        manual = bool(self.manual_edit.text().strip()) if hasattr(self, "manual_edit") else False
        self.connect_button.setEnabled(not self._scanning and self._selected_device() is not None)
        self.manual_button.setEnabled(not self._scanning and manual)

    def _connect_selected(self) -> None:
        if self._scanning:
            return
        d = self._selected_device()
        if d is None:
            return
        self.connectRequested.emit(str(d.get("address")), str(d.get("name") or d.get("address")))
        self.accept()

    def _connect_manual(self) -> None:
        if self._scanning:
            return
        address = self.manual_edit.text().strip()
        if not address:
            self.status_label.setText("Введите Bluetooth-адрес устройства.")
            return
        if len(address) < 5:
            self.status_label.setText("Адрес слишком короткий. Пример: AA:BB:CC:DD:EE:FF.")
            return
        self.connectRequested.emit(address, address)
        self.accept()
