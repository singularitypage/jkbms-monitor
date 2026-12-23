"""Home page — official-app hierarchy in the Fluent Monitor visual language."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .onboarding import OnboardingPage
from .protocol import BmsSettings, CellInfo, DeviceInfo, active_error_labels
from .theme import P
from .widgets import (
    Callout, Card, HeroSocGauge, HLine, MetricTile, PageColumn, SegmentedControl,
    TrendChart, fnum, make_scroll,
)


class _StatePiece(QWidget):
    """One item of the official top strip: 'Зарядка ● Вкл.'."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 5, 11, 5)
        lay.setSpacing(7)
        self.title = QLabel(title)
        self.title.setObjectName("stateStripTitle")
        self.dot = QLabel("●")
        self.value = QLabel("—")
        self.value.setObjectName("stateStripValue")
        lay.addWidget(self.title)
        lay.addWidget(self.dot)
        lay.addWidget(self.value)
        lay.addStretch(1)
        self.set_state(None)

    def set_state(self, active: bool | None) -> None:
        if active is None:
            color, text = P.muted, "—"
        elif active:
            color, text = P.accent, "Вкл."
        else:
            color, text = P.muted, "Выкл."
        self.dot.setStyleSheet(f"color: {color}; background: transparent; border: none; font-size: 10px;")
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {color}; background: transparent; border: none; font-size: 15px; font-weight: 650;")
        self.title.setStyleSheet(f"color: {P.text}; background: transparent; border: none; font-size: 15px; font-weight: 600;")


def _vstrip() -> QFrame:
    line = QFrame()
    line.setFixedWidth(1)
    line.setFixedHeight(26)
    line.setStyleSheet(f"background-color: {P.border_soft}; border: none;")
    return line


class HomePage(QWidget):
    scanRequested = Signal()
    lastConnectRequested = Signal()
    demoRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)

        self.onboarding = OnboardingPage()
        self.onboarding.scanRequested.connect(self.scanRequested.emit)
        self.onboarding.lastConnectRequested.connect(self.lastConnectRequested.emit)
        self.onboarding.demoRequested.connect(self.demoRequested.emit)
        self.stack.addWidget(make_scroll(self.onboarding))

        self._info: CellInfo | None = None
        self._settings: BmsSettings | None = None
        self._device: DeviceInfo | None = None
        self._demo = False
        self._stale = False
        self._stale_age = 0.0
        self._history: list[dict] = []

        col = PageColumn(max_width=1120, top=0, bottom=12)
        self._col = col
        self.alert = Callout("", "", "warn", "alert")
        self.alert.setVisible(False)
        col.vbox.addWidget(self.alert)

        # -- official top strip: charge / discharge / balance -----------------
        strip = Card(padding=10, spacing=0)
        strip.setMinimumHeight(56)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.piece_charge = _StatePiece("Зарядка")
        self.piece_discharge = _StatePiece("Разряд")
        self.piece_balance = _StatePiece("Баланс")
        row.addWidget(self.piece_charge, 1)
        row.addWidget(_vstrip())
        row.addWidget(self.piece_discharge, 1)
        row.addWidget(_vstrip())
        row.addWidget(self.piece_balance, 1)
        strip.vbox.addLayout(row)
        col.vbox.addWidget(strip)

        # -- official huge ring with voltage / current pills inside ----------
        gauge_row = QHBoxLayout()
        gauge_row.setContentsMargins(0, 1, 0, 1)
        gauge_row.addStretch(1)
        self.gauge = HeroSocGauge(356)
        gauge_row.addWidget(self.gauge)
        gauge_row.addStretch(1)
        col.vbox.addLayout(gauge_row)

        # -- official 4 x 2 metric grid ---------------------------------------
        metrics = QGridLayout()
        metrics.setHorizontalSpacing(12)
        metrics.setVerticalSpacing(12)
        self.tile_vmax = MetricTile("Макс. напряжение", "В", "blue")
        self.tile_vmin = MetricTile("Мин. напряжение", "В", "danger")
        self.tile_delta = MetricTile("Разброс напряжений", "В", "accent")
        self.tile_bal = MetricTile("Ток балансировки", "А", "accent")
        self.tile_capacity = MetricTile("Ёмкость", "А·ч", "accent")
        self.tile_remaining = MetricTile("Остаточная ёмкость", "А·ч", "accent")
        self.tile_temp = MetricTile("Макс. температура", "°C", "amber")
        self.tile_chem = MetricTile("Тип элементов", "", "accent")
        for i, tile in enumerate((self.tile_vmax, self.tile_vmin, self.tile_delta, self.tile_bal,
                                  self.tile_capacity, self.tile_remaining, self.tile_temp, self.tile_chem)):
            metrics.addWidget(tile, i // 4, i % 4)
        for c in range(4):
            metrics.setColumnStretch(c, 1)
        col.vbox.addLayout(metrics)

        # -- official current / power / state block ---------------------------
        summary = Card(padding=16, spacing=8)
        srow = QHBoxLayout()
        srow.setContentsMargins(0, 0, 0, 0)
        srow.setSpacing(12)
        self._current_value, self._current_caption = self._mini(srow, "Ток")
        srow.addWidget(_vstrip())
        self._power_value, self._power_caption = self._mini(srow, "Мощность")
        summary.vbox.addLayout(srow)
        summary.vbox.addWidget(HLine())
        state_row = QHBoxLayout()
        state_row.addWidget(QLabel())  # keeps the same left rhythm; text below
        self.state_line = QLabel("Состояние: —")
        self.state_line.setStyleSheet(f"color: {P.accent}; font-size: 15px; font-weight: 600;")
        state_row.addWidget(self.state_line)
        state_row.addStretch(1)
        summary.vbox.addLayout(state_row)
        col.vbox.addWidget(summary)

        # -- previous trend chart is kept, collapsed by default ---------------
        self.chart_toggle = QPushButton("Показать график за сеанс")
        self.chart_toggle.setObjectName("quiet")
        self.chart_toggle.setCheckable(True)
        self.chart_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chart_toggle.toggled.connect(self._toggle_chart)
        toggle_row = QHBoxLayout()
        toggle_row.addStretch(1)
        toggle_row.addWidget(self.chart_toggle)
        toggle_row.addStretch(1)
        col.vbox.addLayout(toggle_row)

        self.chart_wrap = QWidget()
        cw = QVBoxLayout(self.chart_wrap)
        cw.setContentsMargins(0, 0, 0, 0)
        cw.setSpacing(0)
        chart_card = Card(padding=16, spacing=4)
        chead = QHBoxLayout()
        ct = QLabel("Динамика за сеанс")
        ct.setObjectName("cardTitle")
        chead.addWidget(ct)
        chead.addStretch(1)
        self.chart_switch = SegmentedControl([("voltage", "Напряжение"), ("current", "Ток"), ("soc", "Заряд")], "voltage")
        self.chart_switch.changed.connect(self._set_chart_metric)
        chead.addWidget(self.chart_switch)
        chart_card.vbox.addLayout(chead)
        self.trend_chart = TrendChart()
        self.trend_chart.setMinimumHeight(186)
        chart_card.vbox.addWidget(self.trend_chart)
        cw.addWidget(chart_card)
        self.chart_wrap.setVisible(False)
        col.vbox.addWidget(self.chart_wrap)
        col.vbox.addStretch(1)
        self.stack.addWidget(make_scroll(col))

    def _mini(self, row: QHBoxLayout, caption: str) -> tuple[QLabel, QLabel]:
        box = QVBoxLayout()
        box.setSpacing(0)
        cap = QLabel(caption)
        cap.setObjectName("metricCaption")
        val = QLabel("—")
        val.setObjectName("metricValue")
        box.addWidget(cap)
        box.addWidget(val)
        row.addLayout(box, 1)
        return val, cap

    # ------------------------------------------------------------------
    def show_onboarding(self) -> None:
        self.stack.setCurrentIndex(0)

    def show_home(self) -> None:
        self.stack.setCurrentIndex(1)

    def set_last_device(self, name: str, address: str) -> None:
        self.onboarding.set_last_device(name, address)

    def set_history(self, samples: list[dict]) -> None:
        self._history = samples
        self.trend_chart.set_samples(samples)

    def _set_chart_metric(self, metric: str) -> None:
        self.trend_chart.set_metric(metric)

    def _toggle_chart(self, checked: bool) -> None:
        self.chart_wrap.setVisible(bool(checked))
        self.chart_toggle.setText("Скрыть график" if checked else "Показать график за сеанс")

    def set_settings(self, settings: BmsSettings | None) -> None:
        self._settings = settings
        if self._info is not None:
            self._refresh()

    def set_device_info(self, device: DeviceInfo | None) -> None:
        self._device = device
        if self._info is not None:
            self._refresh()

    def set_demo(self, active: bool) -> None:
        self._demo = bool(active)
        if self._info is not None:
            self._refresh()

    def set_stale(self, stale: bool, age: float = 0.0) -> None:
        self._stale = bool(stale)
        self._stale_age = age
        if self._info is not None:
            self._refresh()

    def set_cell_info(self, info: CellInfo) -> None:
        self._info = info
        self._stale = False
        self._stale_age = 0.0
        self._refresh()

    def reset(self) -> None:
        """Forget the previous battery before starting a new session."""
        self._info = None
        self._settings = None
        self._device = None
        self._demo = False
        self._stale = False
        self._stale_age = 0.0
        self._history = []
        self.alert.setVisible(False)
        self.trend_chart.set_samples([])
        self.gauge.set_values(None, None, None)
        self.piece_charge.set_state(None)
        self.piece_discharge.set_state(None)
        self.piece_balance.set_state(None)
        self.show_onboarding()

    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        info = self._info
        if info is None:
            return
        settings = self._settings
        self.show_home()

        self.gauge.set_values(info.soc, info.pack_voltage, info.current)
        self.piece_charge.set_state(info.charge_mos)
        self.piece_discharge.set_state(info.discharge_mos)
        self.piece_balance.set_state(info.balancing_action != 0)

        self.tile_vmax.set_value(fnum(info.max_cell_voltage, 3), "В",
                                 f"Ячейка № {info.max_cell_number}", "blue")
        self.tile_vmin.set_value(fnum(info.min_cell_voltage, 3), "В",
                                 f"Ячейка № {info.min_cell_number}", "danger")
        self.tile_delta.set_value(fnum(info.delta_cell_voltage, 3), "В",
                                  "Максимум − минимум", "accent")
        self.tile_bal.set_value(fnum(info.balancing_current, 3), "А",
                                "Балансир: " + ("вкл." if info.balancing_action else "выкл."), "accent")

        # Capacity is the configured nominal value, exactly like Capacity in
        # the mobile app. The BMS estimate and SOH are shown separately so
        # they cannot be mistaken for the rated capacity.
        if settings is not None:
            self.tile_capacity.set_value(fnum(settings.nominal_capacity, 1), "А·ч",
                                         "Номинал из настроек BMS", "accent")
        else:
            self.tile_capacity.set_value("—", "А·ч", "Настройки BMS ещё не получены", "accent")
        estimate = info.full_charge_capacity
        soh_text = f"SOH {info.soh} %" if info.soh else "SOH —"
        self.tile_remaining.set_value(
            fnum(info.remaining_capacity, 1), "А·ч",
            f"Полный заряд BMS: {fnum(estimate, 1)} А·ч · {soh_text}", "accent",
        )

        temps = [t for t in (list(info.temp_sensors) + [info.mos_temperature]) if t is not None]
        hottest = max(temps) if temps else None
        self.tile_temp.set_value(fnum(hottest, 1), "°C",
                                 (("MOSFET " + fnum(info.mos_temperature, 1) + " °C")
                                  if info.mos_temperature is not None else "среднее по датчикам"), "amber")
        self.tile_chem.set_value(info.battery_type or "—", "",
                                 (f"Код BMS: {info.battery_type_code}" if info.battery_type_code in (0, 1, 2) else ""),
                                 "accent")

        self._current_value.setText(fnum(info.current, 2, signed=True) + " А")
        self._power_value.setText(fnum(info.power, 1, signed=True) + " Вт")
        state = self._state_text(info)
        self.state_line.setText("Состояние: " + state)
        self.state_line.setStyleSheet(f"color: {self._state_color(info)}; font-size: 15px; font-weight: 600;")
        self._refresh_alert()

    @staticmethod
    def _state_text(info: CellInfo) -> str:
        if info.current > 0.05:
            return "Заряд"
        if info.current < -0.05:
            return "Разряд"
        return "Ожидание"

    @staticmethod
    def _state_color(info: CellInfo) -> str:
        if info.current > 0.05:
            return P.accent
        if info.current < -0.05:
            return P.blue
        return P.text2

    def _refresh_alert(self) -> None:
        if self._demo:
            # The persistent header badge and device subtitle already mark the
            # session as synthetic; a second orange banner would be redundant.
            self.alert.setVisible(False)
            return
        if self._stale:
            self.alert.set_message(
                "Данные устарели",
                f"Последний кадр был {int(self._stale_age)} с назад. Ожидаю восстановление связи с BMS…",
                "warn", "alert",
            )
            self.alert.setVisible(True)
            return
        info = self._info
        if info is None:
            self.alert.setVisible(False)
            return
        mask = info.error_mask
        warnings: list[str] = []
        # bit 4 is a normal "fully charged" status, not an error
        if mask & (1 << 19):
            warnings.append("Пожалуйста, незамедлительно смените свой пароль авторизации.")
            mask &= ~(1 << 19)
        mask &= ~(1 << 4)
        wire_cells = [str(c.number) for c in info.cells if c.wire_warning]
        if wire_cells:
            # bit 0 is the wire-resistance flag; show the concrete cells instead
            mask &= ~1
            warnings.append("Проверьте балансировочные провода: ячейки " + ", ".join(wire_cells))
        warnings.extend(active_error_labels(mask))
        if not warnings:
            self.alert.setVisible(False)
            return
        if len(warnings) == 1:
            self.alert.set_message(warnings[0], "", "warn", "alert")
        else:
            self.alert.set_message("Предупреждения BMS", " • ".join(warnings), "warn", "alert")
        self.alert.setVisible(True)
