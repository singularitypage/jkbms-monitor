"""Settings tab: read-only BMS parameters plus app / OTA information."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from . import __version__
from .icons import icon
from .protocol import BmsSettings, FrameLayout
from .theme import P
from .widgets import (
    Callout, Card, EmptyPanel, HLine, IconBadge, PageColumn, Pill, fnum, make_scroll,
)

GITHUB_URL = "https://github.com/singularitypage/jkbms-monitor"


def _v3(value: float) -> str:
    return fnum(value, 3) + " В"


def _v1(value: float) -> str:
    return fnum(value, 1) + " А"


def _a(value: float) -> str:
    return fnum(value, 1) + " А·ч"


def _deg(value: float) -> str:
    return fnum(value, 1, signed=True) + " °C"


def _sec(value) -> str:
    return f"{int(value)} с"


def _bool(value: bool) -> str:
    return "включено" if value else "выключено"


class SettingsCard(Card):
    def __init__(self, title: str, icon_name: str, rows: list[tuple[str, object, object]],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=18, spacing=10)
        top = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("cardTitle")
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(IconBadge(icon_name, P.accent, P.accent_dark, 32, 18))
        self.vbox.addLayout(top)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        self._rows: list[tuple[QLabel, QLabel, object, object]] = []
        for r, (label_text, getter, formatter) in enumerate(rows):
            label = QLabel(label_text)
            label.setObjectName("settingLabel")
            label.setWordWrap(True)
            value = QLabel("—")
            value.setObjectName("settingValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(label, r, 0)
            grid.addWidget(value, r, 1)
            self._rows.append((label, value, getter, formatter))
        self.vbox.addLayout(grid)
        self.vbox.addStretch(1)

    def set_settings(self, settings: BmsSettings) -> None:
        for label, widget, getter, formatter in self._rows:
            try:
                value = getter(settings)
            except Exception:
                value = None
            visible = value is not None
            label.setVisible(visible)
            widget.setVisible(visible)
            if visible:
                widget.setText(formatter(value) if formatter else str(value))


class SettingsPage(QWidget):
    checkUpdatesRequested = Signal()
    autoCheckChanged = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)
        self.empty = EmptyPanel(
            "sliders", "Настройки BMS ещё не получены",
            "После подключения здесь появятся пороги защит, токи, температуры и логика BMS. "
            "Для самых старых JK04 этот раздел не поддерживается.",
        )
        self.stack.addWidget(self.empty)

        col = PageColumn(max_width=1120, top=2, bottom=16)
        # heading
        head = QHBoxLayout()
        title = QLabel("Настройки BMS")
        title.setStyleSheet("font-size: 28px; font-weight: 700; color: #F5FAFD;")
        sub = QLabel("Пороги защит и параметры батареи — только просмотр")
        sub.setObjectName("pageSubtitle")
        head.addWidget(title)
        head.addSpacing(12)
        head.addWidget(sub)
        head.addStretch(1)
        head.addWidget(Pill("ТОЛЬКО ЧТЕНИЕ", "info", dot=True))
        col.vbox.addLayout(head)
        col.vbox.addWidget(Callout(
            "Приложение не изменяет настройки BMS",
            "Отправляются только запросы чтения 0x97 и 0x96. Пароли не показываются в интерфейсе и не попадают в отчёт; "
            "HEX-журнал маскирует поля паролей и пользовательских данных.",
            "info", "lock",
        ))

        left_rows = [
            ("Минимальное напряжение ячейки (UVP)", lambda s: s.cell_uvp, _v3),
            ("Восстановление после UVP (UVPR)", lambda s: s.cell_uvpr, _v3),
            ("Максимальное напряжение ячейки (OVP)", lambda s: s.cell_ovp, _v3),
            ("Восстановление после OVP (OVPR)", lambda s: s.cell_ovpr, _v3),
            ("Напряжение старта балансировки", lambda s: s.balance_start_voltage, _v3),
            ("Порог разбаланса (балансировки)", lambda s: s.balance_trigger_voltage * 1000.0,
             lambda x: fnum(x, 0) + " мВ"),
        ]
        current_rows = [
            ("Максимальный ток заряда", lambda s: s.max_charge_current, _v1),
            ("Максимальный ток разряда", lambda s: s.max_discharge_current, _v1),
            ("Максимальный ток балансировки", lambda s: s.max_balance_current, _v1),
            ("Номинальная ёмкость (Capacity)", lambda s: s.nominal_capacity, _a),
            ("Задержка OCP заряда", lambda s: s.charge_ocp_delay, _sec),
            ("Восстановление после OCP заряда", lambda s: s.charge_ocp_recovery, _sec),
            ("Задержка OCP разряда", lambda s: s.discharge_ocp_delay, _sec),
            ("Восстановление после OCP разряда", lambda s: s.discharge_ocp_recovery, _sec),
            ("Восстановление после КЗ", lambda s: s.short_circuit_recovery, _sec),
            ("Задержка защиты от КЗ", lambda s: s.short_circuit_delay_us, lambda x: f"{int(x)} мкс"),
        ]
        energy_rows = [
            ("SOC 100% — напряжение ячейки", lambda s: s.soc100_voltage if s.layout is FrameLayout.JK02_32S else None, _v3),
            ("SOC 0% — напряжение ячейки", lambda s: s.soc0_voltage if s.layout is FrameLayout.JK02_32S else None, _v3),
            ("Зарядное напряжение (RCV)", lambda s: s.request_charge_voltage if s.layout is FrameLayout.JK02_32S else None, _v3),
            ("Float-напряжение (RFV)", lambda s: s.request_float_voltage if s.layout is FrameLayout.JK02_32S else None, _v3),
            ("Отключение при низком напряжении", lambda s: s.power_off_voltage, _v3),
            ("Smart sleep — напряжение", lambda s: s.smart_sleep_voltage if s.layout is FrameLayout.JK02_32S else None, _v3),
            ("Время предзаряда", lambda s: s.precharge_time if s.layout is FrameLayout.JK02_32S else None, _sec),
            ("Адрес устройства", lambda s: s.device_address if s.layout is FrameLayout.JK02_32S else None,
             lambda x: f"0x{int(x):08X}"),
        ]
        temp_rows = [
            ("Перегрев при заряде (OTP)", lambda s: s.charge_otp, _deg),
            ("Восстановление после OTP заряда", lambda s: s.charge_otp_recovery, _deg),
            ("Переохлаждение при заряде (UTP)", lambda s: s.charge_utp, _deg),
            ("Восстановление после UTP заряда", lambda s: s.charge_utp_recovery, _deg),
            ("Перегрев при разряде (OTP)", lambda s: s.discharge_otp, _deg),
            ("Восстановление после OTP разряда", lambda s: s.discharge_otp_recovery, _deg),
            ("Переохлаждение при разряде (UTP)", lambda s: s.discharge_utp if s.layout is FrameLayout.JK02_32S else None, _deg),
            ("Восстановление после UTP разряда", lambda s: s.discharge_utp_recovery if s.layout is FrameLayout.JK02_32S else None, _deg),
            ("Перегрев MOSFET", lambda s: s.mos_otp, _deg),
            ("Восстановление после перегрева MOSFET", lambda s: s.mos_otp_recovery, _deg),
        ]
        state_rows = [
            ("Число последовательных ячеек", lambda s: s.cell_count, lambda x: f"{int(x)}S"),
            ("Контроллер заряда", lambda s: s.charge_enabled, _bool),
            ("Контроллер разряда", lambda s: s.discharge_enabled, _bool),
            ("Балансировщик", lambda s: s.balancer_enabled, _bool),
            ("Подогрев", lambda s: s.heating_enabled if s.layout is FrameLayout.JK02_32S else None, _bool),
            ("Старт подогрева", lambda s: s.heating_start_temp if s.layout is FrameLayout.JK02_32S else None,
             lambda x: fnum(x, 0, signed=True) + " °C"),
            ("Стоп подогрева", lambda s: s.heating_stop_temp if s.layout is FrameLayout.JK02_32S else None,
             lambda x: fnum(x, 0, signed=True) + " °C"),
            ("Smart sleep — задержка", lambda s: s.smart_sleep_delay if s.layout is FrameLayout.JK02_32S else None,
             lambda x: f"{int(x)} ч"),
        ]
        cols = QHBoxLayout()
        cols.setSpacing(14)
        left_col = QVBoxLayout()
        left_col.setSpacing(14)
        right_col = QVBoxLayout()
        right_col.setSpacing(14)
        self.card_uvp = SettingsCard("Защита ячеек", "shield", left_rows)
        self.card_current = SettingsCard("Токи и задержки", "pulse", current_rows)
        self.card_energy = SettingsCard("Энергетика и сервис", "bolt", energy_rows)
        self.card_temp = SettingsCard("Температурные пороги", "temp", temp_rows)
        self.card_state = SettingsCard("Состояние и функции", "sliders", state_rows)
        self.cards = [self.card_uvp, self.card_current, self.card_energy, self.card_temp, self.card_state]
        left_col.addWidget(self.card_uvp)
        left_col.addWidget(self.card_current)
        left_col.addWidget(self.card_energy)
        left_col.addStretch(1)
        right_col.addWidget(self.card_temp)
        right_col.addWidget(self.card_state)
        right_col.addStretch(1)
        cols.addLayout(left_col, 1)
        cols.addLayout(right_col, 1)
        col.vbox.addLayout(cols)

        # -- app / OTA card ----------------------------------------------------
        app_card = Card(padding=18, spacing=10)
        ah = QHBoxLayout()
        at = QLabel("Приложение и обновления")
        at.setObjectName("cardTitle")
        ah.addWidget(at)
        ah.addStretch(1)
        ah.addWidget(IconBadge("download", P.accent, P.accent_dark, 32, 18))
        app_card.vbox.addLayout(ah)
        app_grid = QGridLayout()
        app_grid.setHorizontalSpacing(12)
        app_grid.setVerticalSpacing(10)
        app_grid.setColumnStretch(1, 1)
        ver_cap = QLabel("Версия")
        ver_cap.setObjectName("settingLabel")
        self.version_label = QLabel(__version__)
        self.version_label.setObjectName("settingValue")
        repo_cap = QLabel("Исходный код")
        repo_cap.setObjectName("settingLabel")
        self.repo_label = QLabel(f'<a href="{GITHUB_URL}" style="color:{P.accent}; text-decoration:none">github.com/singularitypage/jkbms-monitor</a>')
        self.repo_label.setOpenExternalLinks(True)
        self.repo_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        ota_cap = QLabel("Обновления приложения")
        ota_cap.setObjectName("settingLabel")
        self.ota_status = QLabel("OTA через GitHub Releases: приложение, не прошивка BMS")
        self.ota_status.setObjectName("settingValue")
        self.ota_status.setWordWrap(True)
        app_grid.addWidget(ver_cap, 0, 0)
        app_grid.addWidget(self.version_label, 0, 1)
        app_grid.addWidget(repo_cap, 1, 0)
        app_grid.addWidget(self.repo_label, 1, 1)
        app_grid.addWidget(ota_cap, 2, 0)
        app_grid.addWidget(self.ota_status, 2, 1)
        app_card.vbox.addLayout(app_grid)
        app_actions = QHBoxLayout()
        self.update_button = QPushButton("Проверить обновления")
        self.update_button.setObjectName("secondary")
        self.update_button.setIcon(icon("download", P.text))
        self.update_button.clicked.connect(self.checkUpdatesRequested.emit)
        app_actions.addWidget(self.update_button)
        self.auto_check = QCheckBox("Проверять обновления при запуске")
        self.auto_check.toggled.connect(self.autoCheckChanged.emit)
        app_actions.addWidget(self.auto_check)
        app_actions.addStretch(1)
        app_card.vbox.addLayout(app_actions)
        self.ota_note = QLabel("Обновляется только ПК-приложение. Прошивка BMS и её настройки не изменяются. "
                               "Загруженный архив проверяется по SHA-256; установка начинается только после вашего подтверждения.")
        self.ota_note.setObjectName("cardSubtitle")
        self.ota_note.setWordWrap(True)
        app_card.vbox.addWidget(self.ota_note)
        col.vbox.addWidget(app_card)

        self.stack.addWidget(make_scroll(col))

    def set_settings(self, settings: BmsSettings) -> None:
        for card in self.cards:
            card.set_settings(settings)
        self.stack.setCurrentIndex(1)

    def show_empty(self) -> None:
        self.stack.setCurrentIndex(0)

    def set_auto_check(self, enabled: bool) -> None:
        self.auto_check.blockSignals(True)
        self.auto_check.setChecked(bool(enabled))
        self.auto_check.blockSignals(False)

    def set_update_status(self, text: str) -> None:
        self.ota_status.setText(text)
