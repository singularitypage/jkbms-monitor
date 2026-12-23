"""Status tab — Real-time fields and cell/wire-resistance grids like the mobile app."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget,
)

from .protocol import BmsSettings, CellInfo, DeviceInfo
from .theme import P
from .widgets import (
    Card, EmptyPanel, FieldRow, HLine, PageColumn, SlotsGrid, fnum, make_scroll,
)


def _temp(value: float | None) -> str:
    return "—" if value is None else fnum(value, 1) + " °C"


class _HeroField(QWidget):
    def __init__(self, caption: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.caption = QLabel("• " + caption)
        self.caption.setObjectName("statusHeroLabel")
        self.value = QLabel("—")
        self.value.setObjectName("statusHeroValue")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.caption, 1)
        lay.addWidget(self.value, 0)

    def set_value(self, text: str, tone: str = "accent") -> None:
        self.value.setText(text)
        colors = {"accent": P.accent, "muted": P.muted, "blue": P.blue,
                  "amber": P.amber, "danger": P.danger, "text": P.text}
        self.value.setStyleSheet(f"color: {colors.get(tone, P.accent)};")


class StatusPage(QWidget):
    scanRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._info: CellInfo | None = None
        self._settings: BmsSettings | None = None
        self._device: DeviceInfo | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)

        self.empty = EmptyPanel(
            "pulse", "Статус BMS появится после подключения",
            "Здесь будут все поля Real-time, напряжения ячеек и сопротивление балансировочных проводов. "
            "Подключите BMS по Bluetooth.", "Найти BMS",
        )
        self.empty.button.clicked.connect(self.scanRequested.emit)
        self.stack.addWidget(self.empty)

        col = PageColumn(max_width=1120, top=2, bottom=14)
        heading = QHBoxLayout()
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {P.accent}; font-size: 14px; background: transparent;")
        title = QLabel("Real-time")
        title.setStyleSheet("font-size: 28px; font-weight: 700; color: #F5FAFD;")
        heading.addWidget(dot)
        heading.addWidget(title)
        heading.addSpacing(5)
        self.updated_label = QLabel("поток данных по Bluetooth LE")
        self.updated_label.setObjectName("cardSubtitle")
        heading.addWidget(self.updated_label)
        heading.addStretch(1)
        col.vbox.addLayout(heading)

        # -- official Real-time two-column field list -------------------------
        rt_card = Card(padding=18, spacing=10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(48)
        grid.setVerticalSpacing(0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        specs = [
            ("power", "Мощность батареи"), ("avg", "Среднее ячейки"),
            ("capacity", "Ёмкость"), ("delta", "Разброс напряжений"),
            ("remaining", "Остаточная ёмкость"), ("bal_current", "Ток балансировки"),
            ("cmos", "Температура CMOS"), ("cycles", "Счётчик циклов"),
            ("t1", "Батарея T1"), ("cycle_capacity", "Ёмкость циклов"),
            ("t2", "Батарея T2"), ("emergency", "Аварийное время"),
            ("details", "Журнал событий"), ("sleep_timer", "Таймер сна"),
            ("chem", "Тип элементов"), ("lcd", "LCD-сигнализация"),
            ("bal", "Балансировка"), ("soh", "SOH — оценка BMS"),
            ("full_charge", "Оценка полного заряда BMS"), (None, None),
        ]
        self.fields: dict[str, FieldRow] = {}
        for r, (left, right) in enumerate(zip(specs[::2], specs[1::2])):
            for column, (key, caption) in enumerate((left, right)):
                if not key:
                    continue
                row = FieldRow(caption)
                grid.addWidget(row, r, column)
                self.fields[key] = row
        rt_card.vbox.addLayout(grid)
        note = QLabel("«Ёмкость» — номинал из настроек BMS. «Оценка полного заряда BMS» и SOH — отдельные оценки BMS; "
                      "они могут отличаться от номинала. Цифры не являются лабораторным измерением.")
        note.setObjectName("cardSubtitle")
        note.setWordWrap(True)
        rt_card.vbox.addWidget(note)
        col.vbox.addWidget(rt_card)

        # -- official prominent battery voltage/current block ----------------
        hero_card = Card(padding=16, spacing=4)
        hero_grid = QGridLayout()
        hero_grid.setHorizontalSpacing(48)
        hero_grid.setVerticalSpacing(0)
        hero_grid.setColumnStretch(0, 1)
        hero_grid.setColumnStretch(1, 1)
        self.hero: dict[str, _HeroField] = {}
        for key, caption, r, c in (
            ("voltage", "Напряжение батареи", 0, 0),
            ("current", "Ток", 0, 1),
            ("soc", "Остаточный заряд", 1, 0),
            ("charge", "Заряд", 1, 1),
            ("discharge", "Разряд", 2, 1),
        ):
            field = _HeroField(caption)
            hero_grid.addWidget(field, r, c)
            self.hero[key] = field
        hero_card.vbox.addLayout(hero_grid)
        col.vbox.addWidget(hero_card)

        # -- official Cell Voltages grid --------------------------------------
        col.vbox.addWidget(HLine())
        col.vbox.addLayout(self._section_header("Напряжения ячеек (В)"))
        self.cell_grid = SlotsGrid()
        col.vbox.addWidget(self.cell_grid)
        self.cell_note = QLabel("Синий — максимум, красный — минимум; неактивные позиции показаны как «--».")
        self.cell_note.setObjectName("cardSubtitle")
        self.cell_note.setWordWrap(True)
        col.vbox.addWidget(self.cell_note)

        col.vbox.addWidget(HLine())
        col.vbox.addLayout(self._section_header("Сопротивление баланс. провода (Ω)"))
        self.resistance_grid = SlotsGrid()
        col.vbox.addWidget(self.resistance_grid)
        rnote = QLabel("Сопротивление цепи/балансировочного провода по измерению BMS (в омах). "
                       "Это не точное внутреннее сопротивление аккумуляторной ячейки.")
        rnote.setObjectName("cardSubtitle")
        rnote.setWordWrap(True)
        col.vbox.addWidget(rnote)
        col.vbox.addStretch(1)
        self.stack.addWidget(make_scroll(col))

    @staticmethod
    def _section_header(title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {P.accent}; font-size: 12px; background: transparent;")
        label = QLabel(title)
        label.setStyleSheet("color: #F3F9FC; font-size: 21px; font-weight: 650;")
        row.addWidget(dot)
        row.addWidget(label)
        row.addStretch(1)
        return row

    # ------------------------------------------------------------------
    def show_empty(self) -> None:
        self.stack.setCurrentIndex(0)

    def set_settings(self, settings: BmsSettings | None) -> None:
        self._settings = settings
        if self._info is not None:
            self._refresh()

    def set_device_info(self, device: DeviceInfo | None) -> None:
        self._device = device

    def set_cell_info(self, info: CellInfo) -> None:
        self._info = info
        self.stack.setCurrentIndex(1)
        self._refresh()

    def reset(self) -> None:
        self._info = None
        self._settings = None
        self._device = None
        self.show_empty()

    def _refresh(self) -> None:
        info = self._info
        if info is None:
            return
        settings = self._settings
        f = self.fields
        f["power"].set_value(fnum(info.power, 1, signed=True) + " Вт")
        f["avg"].set_value(fnum(info.average_cell_voltage, 3) + " В")
        if settings is not None:
            f["capacity"].set_value(fnum(settings.nominal_capacity, 1) + " А·ч")
        else:
            f["capacity"].set_value("—", "muted")
        f["delta"].set_value(fnum(info.delta_cell_voltage, 3) + " В")
        f["remaining"].set_value(fnum(info.remaining_capacity, 1) + " А·ч")
        f["bal_current"].set_value(fnum(info.balancing_current, 3) + " А")
        f["cmos"].set_value(_temp(info.mos_temperature))
        f["cycles"].set_value(str(info.cycle_count))
        f["t1"].set_value(_temp(info.temp_sensors[0]))
        f["cycle_capacity"].set_value(fnum(info.cycle_capacity, 1) + " А·ч")
        f["t2"].set_value(_temp(info.temp_sensors[1]))
        f["emergency"].set_value(f"{info.emergency_seconds} с")
        detail_text = f"{info.detail_log_count:,}".replace(",", " ")
        f["details"].set_value(detail_text)
        f["sleep_timer"].set_value(f"{info.sleep_timer_seconds} с")
        f["chem"].set_value(info.battery_type or "—", "accent" if info.battery_type else "muted")
        f["lcd"].set_value("Вкл." if info.lcd_alarm else "Выкл.",
                            "amber" if info.lcd_alarm else "accent")
        f["bal"].set_value("Вкл." if info.balancing_action else "Выкл.",
                            "accent" if info.balancing_action else "muted")
        f["soh"].set_value(f"{info.soh} %" if info.soh else "—")
        f["full_charge"].set_value(
            fnum(info.full_charge_capacity, 1) + " А·ч" if info.full_charge_capacity else "—"
        )

        h = self.hero
        h["voltage"].set_value(fnum(info.pack_voltage, 2) + " В")
        h["current"].set_value(fnum(info.current, 2, signed=True) + " А",
                               "accent" if info.current > 0.05 else ("blue" if info.current < -0.05 else "text"))
        h["soc"].set_value(f"{info.soc} %")
        h["charge"].set_value("Вкл." if info.charge_mos else "Выкл.", "accent" if info.charge_mos else "muted")
        h["discharge"].set_value("Вкл." if info.discharge_mos else "Выкл.", "accent" if info.discharge_mos else "muted")

        max_active = max((c.number for c in info.cells), default=0)
        total = 24 if max_active <= 24 else 32
        raw_v = list(info.cell_voltages)
        raw_r = list(info.cell_resistances)
        voltages: list[str] = []
        vcolors: list[str] = []
        resistances: list[str] = []
        rcolors: list[str] = []
        has_range = (info.max_cell_voltage - info.min_cell_voltage) > 0.0005
        for i in range(total):
            raw = raw_v[i] if i < len(raw_v) else 0.0
            active = raw > 0.05
            if not active:
                voltages.append("--")
                vcolors.append(P.muted)
            else:
                voltages.append(fnum(raw, 3))
                if has_range and (i + 1) == info.min_cell_number:
                    vcolors.append(P.danger)
                elif has_range and (i + 1) == info.max_cell_number:
                    vcolors.append(P.blue)
                else:
                    vcolors.append(P.accent)
            if i < len(raw_r):
                resistances.append(fnum(raw_r[i], 3) if active else "0.000")
            else:
                resistances.append("0.000")
            rcolors.append(P.accent if active else P.muted)
        self.cell_grid.set_values(voltages, vcolors, total)
        self.resistance_grid.set_values(resistances, rcolors, total)
