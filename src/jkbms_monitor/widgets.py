"""Reusable Qt widgets for the JK BMS dashboard."""
from __future__ import annotations

import math
from typing import Iterable

from PySide6.QtCore import QDateTime, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QToolTip, QVBoxLayout, QWidget,
)

from .icons import icon, pixmap
from .theme import P


def fnum(value: float | None, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "—"
    text = f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def fvol(value: float | None, digits: int = 3) -> str:
    return fnum(value, digits) + " В"


def fcur(value: float | None, digits: int = 1) -> str:
    return fnum(value, digits, signed=True) + " А"


def fpower(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value) >= 1000:
        return fnum(value / 1000.0, 2, signed=True) + " кВт"
    return fnum(value, 0, signed=True) + " Вт"


def UI_FONT(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont("Segoe UI Variable Text")
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class HLine(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("divider")
        self.setFixedHeight(1)


class IconBadge(QLabel):
    def __init__(self, name: str, color: str = P.accent, bg: str = P.accent_dark,
                 size: int = 36, icon_size: int = 20, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("badgeCircle")
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPixmap(pixmap(name, color, icon_size))
        self.setStyleSheet(f"QLabel#badgeCircle {{ background-color: {bg}; border: none; border-radius: {size // 2}px; }}")


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, padding: int = 20, spacing: int = 10) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.vbox = QVBoxLayout(self)
        self.vbox.setContentsMargins(padding, padding, padding, padding)
        self.vbox.setSpacing(spacing)

    def add_title(self, title: str, subtitle: str = "", right: QWidget | None = None) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("cardTitle")
        col.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("cardSubtitle")
            s.setWordWrap(True)
            col.addWidget(s)
            self.subtitle_label = s
        row.addLayout(col, 1)
        if right is not None:
            row.addWidget(right, 0, Qt.AlignmentFlag.AlignTop)
        self.vbox.addLayout(row)
        self.title_label = t


class StatCard(Card):
    def __init__(self, title: str, icon_name: str, unit: str, sub: str = "",
                 accent: str = P.accent, bg: str = P.accent_dark, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=16, spacing=4)
        self.setMinimumHeight(136)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        top = QHBoxLayout()
        top.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("statTitle")
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(IconBadge(icon_name, accent, bg, 32, 18))
        self.vbox.addLayout(top)
        self.vbox.addStretch(1)
        valrow = QHBoxLayout()
        valrow.setSpacing(6)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("statValue")
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("statUnit")
        valrow.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignBaseline)
        valrow.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        valrow.addStretch(1)
        self.vbox.addLayout(valrow)
        self.sub_label = QLabel(sub)
        self.sub_label.setObjectName("statSub")
        self.sub_label.setWordWrap(False)
        self.vbox.addWidget(self.sub_label)

    def set_value(self, value: str, sub: str | None = None, color: str | None = None) -> None:
        self.value_label.setText(value)
        if sub is not None:
            self.sub_label.setText(sub)
        if color is not None:
            self.value_label.setStyleSheet(f"color: {color};")


class SocGauge(QWidget):
    def __init__(self, diameter: int = 224, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._soc: int | None = None
        self._caption = "нет данных"
        self.setMinimumSize(diameter, diameter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(diameter, diameter)

    def set_values(self, soc: int | None, caption: str = "") -> None:
        self._soc = None if soc is None else max(0, min(100, int(soc)))
        self._caption = caption or "нет данных"
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 24.0
        ring = 15.0
        arc_rect = QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius)
        start_angle = 225.0
        full_span = 270.0

        # quiet scale ticks outside the track
        for i in range(11):
            angle = math.radians(start_angle - i * full_span / 10.0)
            r1 = radius + 15.0
            r2 = radius + 19.0
            painter.setPen(QPen(QColor(P.faint), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(cx + math.cos(angle) * r1, cy - math.sin(angle) * r1),
                             QPointF(cx + math.cos(angle) * r2, cy - math.sin(angle) * r2))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(P.track), ring, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(arc_rect, int(start_angle * 16), int(-full_span * 16))

        if self._soc is not None:
            gradient = QLinearGradient(cx - radius, cy + radius, cx + radius, cy - radius)
            gradient.setColorAt(0.0, QColor("#3EABFF"))
            gradient.setColorAt(0.55, QColor("#3FE1BD"))
            gradient.setColorAt(1.0, QColor("#A1F2D4"))
            pen = QPen(QBrush(gradient), ring, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            span = max(0.0, full_span * self._soc / 100.0)
            painter.drawArc(arc_rect, int(start_angle * 16), int(-span * 16))

            # glowing end cap dot
            end_angle = math.radians(start_angle - span)
            ex = cx + math.cos(end_angle) * radius
            ey = cy - math.sin(end_angle) * radius
            painter.setPen(Qt.PenStyle.NoPen)
            glow = QColor(QColor("#7DF5D0"))
            glow.setAlpha(55)
            painter.setBrush(glow)
            painter.drawEllipse(QPointF(ex, ey), 13.0, 13.0)
            painter.setBrush(QColor("#E8FFF8"))
            painter.drawEllipse(QPointF(ex, ey), 4.0, 4.0)

        painter.setPen(QColor(P.muted))
        painter.setFont(UI_FONT(10, QFont.Weight.Bold))
        painter.drawText(QRectF(cx - 70, cy - 52, 140, 18), Qt.AlignmentFlag.AlignCenter, "SOC")

        value_text = "—" if self._soc is None else f"{self._soc}%"
        painter.setPen(QColor(P.text))
        painter.setFont(UI_FONT(48, QFont.Weight.DemiBold))
        painter.drawText(QRectF(cx - 96, cy - 34, 192, 66), Qt.AlignmentFlag.AlignCenter, value_text)

        painter.setPen(QColor(P.text2))
        painter.setFont(UI_FONT(11, QFont.Weight.Medium))
        painter.drawText(QRectF(cx - 100, cy + 34, 200, 20), Qt.AlignmentFlag.AlignCenter, self._caption)
        painter.end()


class ProgressBar(QWidget):
    def __init__(self, color: str = P.accent, height: int = 9, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._color = color
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(1.0, float(value)))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = rect.height() / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(P.track))
        p.drawRoundedRect(rect, radius, radius)
        if self._value > 0.001:
            width = max(rect.height(), rect.width() * self._value)
            grad = QLinearGradient(0, 0, width, 0)
            grad.setColorAt(0, QColor(self._color))
            grad.setColorAt(1, QColor("#8EF3D5") if self._color == P.accent else QColor(self._color))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(QRectF(0, 0, width, rect.height()), radius, radius)
        p.end()


class TrendChart(QWidget):
    METRICS = {
        "voltage": {"label": "Напряжение", "unit": "В", "color": P.accent, "digits": 2},
        "current": {"label": "Ток", "unit": "А", "color": P.blue, "digits": 2},
        "soc": {"label": "Заряд", "unit": "%", "color": P.amber, "digits": 0},
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._samples: list[dict] = []
        self._metric = "voltage"
        self.setMinimumHeight(205)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_metric(self, metric: str) -> None:
        if metric in self.METRICS:
            self._metric = metric
            self.update()

    def set_samples(self, samples: list[dict]) -> None:
        self._samples = samples
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        plot = QRectF(50, 12, max(20, w - 64), max(20, h - 40))
        conf = self.METRICS[self._metric]
        color = QColor(conf["color"])
        unit = conf["unit"]
        digits = conf["digits"]

        p.setFont(UI_FONT(10, QFont.Weight.Medium))
        p.setPen(QColor(P.muted))
        p.drawText(QRectF(8, 2, 40, 16), Qt.AlignmentFlag.AlignLeft, unit)

        samples = [s for s in self._samples if s.get(self._metric) is not None]
        if len(samples) < 2:
            p.setPen(QPen(QColor(P.grid), 1, Qt.PenStyle.DashLine))
            for i in range(1, 4):
                y = plot.bottom() - i * plot.height() / 4.0
                p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(P.muted))
            p.setFont(UI_FONT(12))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, "График появится после первых измерений")
            p.end()
            return

        values = [float(s[self._metric]) for s in samples]
        lo, hi = min(values), max(values)
        if abs(hi - lo) < 1e-9:
            pad = max(abs(hi) * 0.02, 1.0 if self._metric != "soc" else 2.0)
            lo -= pad
            hi += pad
        else:
            pad = (hi - lo) * 0.16
            lo -= pad
            hi += pad
        span = hi - lo

        def y_pos(value: float) -> float:
            return plot.bottom() - (value - lo) / span * plot.height()

        # horizontal grid + labels
        p.setFont(UI_FONT(10))
        for i in range(4):
            val = hi - i * span / 3.0
            y = y_pos(val)
            p.setPen(QPen(QColor(P.grid), 1, Qt.PenStyle.DashLine if i else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            if self._metric == "soc":
                label = f"{val:.0f}%"
            elif self._metric == "voltage":
                label = fnum(val, digits)
            else:
                label = fnum(val, digits, signed=True)
            p.setPen(QColor(P.muted))
            p.drawText(QRectF(0, y - 9, plot.left() - 8, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        n = len(samples)
        step = (n - 1) and plot.width() / (n - 1)

        def x_pos(i: int) -> float:
            return plot.left() + i * (plot.width() / (n - 1))

        points = [QPointF(x_pos(i), y_pos(values[i])) for i in range(n)]
        # area fill beneath the line
        area_path = QPainterPath(QPointF(points[0].x(), plot.bottom()))
        for pt in points:
            area_path.lineTo(pt)
        area_path.lineTo(points[-1].x(), plot.bottom())
        area_path.closeSubpath()
        fill = QLinearGradient(0, plot.top(), 0, plot.bottom())
        c_top = QColor(color)
        c_top.setAlpha(70)
        c_bottom = QColor(color)
        c_bottom.setAlpha(3)
        fill.setColorAt(0.0, c_top)
        fill.setColorAt(1.0, c_bottom)
        p.save()
        p.setClipRect(plot)
        p.fillPath(area_path, fill)
        line_path = QPainterPath(points[0])
        for pt in points[1:]:
            line_path.lineTo(pt)
        p.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(line_path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(points[-1], 4.0, 4.0)
        halo = QColor(color)
        halo.setAlpha(55)
        p.setBrush(halo)
        p.drawEllipse(points[-1], 8.0, 8.0)
        p.restore()

        # time labels: start, middle, end
        p.setFont(UI_FONT(10))
        p.setPen(QColor(P.muted))
        for idx, align in ((0, Qt.AlignmentFlag.AlignLeft), (n // 2, Qt.AlignmentFlag.AlignHCenter),
                           (n - 1, Qt.AlignmentFlag.AlignRight)):
            ts = samples[idx].get("t")
            text = QDateTime.fromSecsSinceEpoch(int(ts)).toString("HH:mm:ss") if ts else ""
            x = x_pos(idx)
            text_rect = QRectF(x - 45, plot.bottom() + 6, 90, 18)
            if align == Qt.AlignmentFlag.AlignLeft:
                text_rect.moveLeft(x)
            elif align == Qt.AlignmentFlag.AlignRight:
                text_rect.moveRight(x)
            p.drawText(text_rect, align | Qt.AlignmentFlag.AlignVCenter, text)
        p.end()


class CellChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cells = []
        self._mode = "voltage"
        self._bar_hits: list[tuple[QRectF, int]] = []
        self.setMinimumHeight(318)
        self.setMouseTracking(True)

    def set_data(self, cells: list, mode: str = "voltage") -> None:
        self._cells = list(cells or [])
        self._mode = mode
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        for rect, idx in self._bar_hits:
            if rect.contains(pos) and idx < len(self._cells):
                c = self._cells[idx]
                text = (f"Ячейка {c.number}\n{c.voltage:.3f} В".replace(".", ",") +
                        f"\n{c.resistance * 1000:.1f} мОм".replace(".", ","))
                if c.wire_warning:
                    text += "\nЕсть предупреждение по проводу"
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
        QToolTip.hideText()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        QToolTip.hideText()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._bar_hits = []
        w, h = self.width(), self.height()
        left, right, top, bottom = 56, 10, 28, 30
        plot = QRectF(left, top, max(20, w - left - right), max(20, h - top - bottom))
        cells = self._cells
        if not cells:
            p.setPen(QColor(P.muted))
            p.setFont(UI_FONT(12))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, "Нет данных о ячейках")
            p.end()
            return

        voltage_mode = self._mode == "voltage"
        vals = [c.voltage if voltage_mode else c.resistance * 1000.0 for c in cells]
        vmin, vmax = min(vals), max(vals)
        if voltage_mode:
            if vmax - vmin < 0.004:
                mid = (vmax + vmin) / 2.0
                lo, hi = mid - 0.025, mid + 0.025
            else:
                pad = max(0.012, (vmax - vmin) * 0.38)
                lo, hi = vmin - pad, vmax + pad
            axis_digits = 3
            unit = "В  ·  масштаб увеличен"
        else:
            lo = 0.0
            hi = max(vmax * 1.18, 1.0)
            axis_digits = 1
            unit = "мОм"

        span = hi - lo

        def y_for(v: float) -> float:
            return plot.bottom() - (v - lo) / span * plot.height()

        # grid and y labels
        p.setFont(UI_FONT(10))
        for i in range(5):
            val = lo + (hi - lo) * i / 4.0
            y = y_for(val)
            p.setPen(QPen(QColor(P.grid), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(P.muted))
            label = fnum(val, axis_digits) if voltage_mode else fnum(val, axis_digits)
            p.drawText(QRectF(0, y - 9, left - 9, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        p.setPen(QColor(P.muted))
        p.setFont(UI_FONT(10, QFont.Weight.Medium))
        p.drawText(QRectF(left, 2, 260, 18), Qt.AlignmentFlag.AlignLeft, unit)

        n = len(cells)
        slot = plot.width() / n
        bar_w = min(43.0, max(9.0, slot * 0.62))
        value_font = UI_FONT(10, QFont.Weight.DemiBold) if n <= 20 else UI_FONT(8, QFont.Weight.DemiBold)
        number_font = UI_FONT(10, QFont.Weight.Medium) if n <= 20 else UI_FONT(8, QFont.Weight.Medium)
        p.setFont(value_font)
        vmeta = QFontMetrics(value_font)
        for i, c in enumerate(cells):
            val = vals[i]
            color = QColor(P.accent if voltage_mode else P.blue)
            if n > 1 and i == vals.index(vmin):
                color = QColor(P.amber)
            elif n > 1 and i == vals.index(vmax):
                color = QColor(P.blue)
            cx = plot.left() + slot * (i + 0.5)
            x = cx - bar_w / 2.0
            y = y_for(val)
            bar_h = max(3.0, plot.bottom() - y)
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, plot.bottom() - bar_h, bar_w, bar_h), 5.0, 5.0)
            p.fillPath(path, color)
            if c.wire_warning:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(P.amber))
                p.drawEllipse(QPointF(x + bar_w - 3.0, plot.bottom() - bar_h + 6.0), 2.4, 2.4)
            label = fnum(val, 3) if voltage_mode else fnum(val, 1)
            p.setPen(QColor(P.text2))
            p.drawText(QRectF(cx - slot / 2.0, max(1.0, y - 20.0), slot, 16),
                       Qt.AlignmentFlag.AlignCenter, label)
            p.setFont(number_font)
            p.setPen(QColor(P.muted))
            p.drawText(QRectF(cx - slot / 2.0, plot.bottom() + 5.0, slot, 17),
                       Qt.AlignmentFlag.AlignCenter, str(c.number))
            p.setFont(value_font)
            self._bar_hits.append((QRectF(plot.left() + slot * i, plot.top(), slot, plot.height()), i))
        p.end()


class Pill(QFrame):
    TONES = {
        "neutral": (P.text2, "#102233", "#223C52"),
        "ok": (P.accent, P.accent_dark, "#215447"),
        "blue": (P.blue, P.blue_dark, "#274B67"),
        "warn": (P.amber, P.amber_dark, "#5A4322"),
        "danger": (P.danger, P.danger_dark, "#5B2B39"),
    }

    def __init__(self, text: str = "", tone: str = "neutral", dot: bool = True,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(11, 5, 11, 5)
        self._layout.setSpacing(6)
        self.dot = QLabel("●")
        self.dot.setVisible(dot)
        self.label = QLabel(text)
        self.label.setObjectName("pillText")
        self._layout.addWidget(self.dot)
        self._layout.addWidget(self.label)
        self.set_size_policy = self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set(text, tone)

    def set(self, text: str, tone: str = "neutral") -> None:
        fg, bg, border = self.TONES.get(tone, self.TONES["neutral"])
        self.label.setText(text)
        self.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
        )
        self.dot.setStyleSheet(f"color: {fg}; font-size: 9px; background: transparent; border: none;")
        self.label.setStyleSheet(f"color: {fg}; font-size: 11px; font-weight: 600; background: transparent; border: none;")


class Callout(QFrame):
    TONES = {
        "ok": (P.accent_dark, "#1C4A40", P.accent),
        "info": (P.blue_dark, "#234663", P.blue),
        "warn": (P.amber_dark, "#584221", P.amber),
        "danger": (P.danger_dark, "#5A2B39", P.danger),
    }

    def __init__(self, title: str = "", body: str = "", tone: str = "info",
                 icon_name: str = "info", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 18, 12)
        lay.setSpacing(12)
        self.icon = QLabel()
        self.icon.setFixedSize(26, 26)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet("font-size: 13px; font-weight: 650; background: transparent; border: none;")
        self.body_label = QLabel(body)
        self.body_label.setWordWrap(True)
        self.body_label.setStyleSheet("font-size: 12px; background: transparent; border: none;")
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.body_label)
        lay.addLayout(text_col, 1)
        self.set_message(title, body, tone, icon_name)

    def set_message(self, title: str, body: str, tone: str = "info",
                    icon_name: str | None = None) -> None:
        bg, border, fg = self.TONES.get(tone, self.TONES["info"])
        icon_name = icon_name or self._icon_name
        if icon_name == "info" and tone == "ok":
            icon_name = "check"
        if icon_name == "info" and tone == "danger":
            icon_name = "alert"
        self.icon.setPixmap(pixmap(icon_name, fg, 20))
        self.title_label.setText(title)
        self.title_label.setStyleSheet(f"color: {fg}; font-size: 13px; font-weight: 650; background: transparent; border: none;")
        self.body_label.setText(body)
        self.body_label.setVisible(bool(body))
        self.body_label.setStyleSheet("color: #C2D5E5; font-size: 12px; background: transparent; border: none;")
        self.setStyleSheet(f"Callout {{ background-color: {bg}; border: 1px solid {border}; border-radius: 13px; }}")


class SegmentedControl(QFrame):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("segmentWrap")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(1)
        self._buttons: dict[str, QPushButton] = {}
        for key, label in options:
            btn = QPushButton(label)
            btn.setObjectName("segment")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=key: self.changed.emit(k))
            lay.addWidget(btn)
            self._buttons[key] = btn
        self.set_current(current or options[0][0])

    def set_current(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def setTextFor(self, key: str, text: str) -> None:
        if key in self._buttons:
            self._buttons[key].setText(text)


class StateBadge(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("QFrame { background-color: #0C1925; border: 1px solid #1A3145; border-radius: 10px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 8, 11, 8)
        lay.setSpacing(8)
        self.dot = QLabel("●")
        self.dot.setStyleSheet("font-size: 9px; color: #647D93; background: transparent; border: none;")
        self.name = QLabel(title)
        self.name.setObjectName("stateName")
        self.value = QLabel("—")
        self.value.setObjectName("stateValue")
        self.name.setStyleSheet("background: transparent; border: none; color: #98AEC1;")
        self.value.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(self.dot)
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.value)

    def set_state(self, active: bool | None, on_text: str = "вкл", off_text: str = "выкл") -> None:
        if active is None:
            self.dot.setStyleSheet("font-size: 9px; color: #647D93; background: transparent; border: none;")
            self.value.setText("—")
            self.value.setStyleSheet("background: transparent; border: none; color: #6B849B;")
        elif active:
            self.dot.setStyleSheet(f"font-size: 9px; color: {P.accent}; background: transparent; border: none;")
            self.value.setText(on_text)
            self.value.setStyleSheet(f"background: transparent; border: none; color: {P.accent};")
        else:
            self.dot.setStyleSheet("font-size: 9px; color: #647D93; background: transparent; border: none;")
            self.value.setText(off_text)
            self.value.setStyleSheet("background: transparent; border: none; color: #98AEC1;")


# ---------------------------------------------------------------------------
# Fluent v2 components (layout mirrors the official JK BMS app screens)

def make_scroll(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    area.viewport().setAutoFillBackground(False)
    return area


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def fmt_uptime(seconds: int | None) -> str:
    if not seconds or seconds < 0:
        return "—"
    days, rem = divmod(int(seconds), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days} дн {hours} ч {minutes} мин"
    if hours:
        return f"{hours} ч {minutes} мин"
    if minutes:
        return f"{minutes} мин {secs} с"
    return f"{secs} с"


class PageColumn(QWidget):
    """Full-width scroll canvas with a centred, max-width Fluent content column."""

    def __init__(self, max_width: int = 1180, top: int = 0, bottom: int = 10,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageCanvas")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        outer.addLayout(row)
        row.addStretch(1)
        self.inner = QWidget()
        self.inner.setObjectName("pageCanvas")
        self.inner.setMaximumWidth(max_width)
        self.inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        row.addWidget(self.inner, 200)
        row.addStretch(1)
        self.vbox = QVBoxLayout(self.inner)
        self.vbox.setContentsMargins(0, top, 3, bottom)
        self.vbox.setSpacing(14)


class HeroSocGauge(QWidget):
    """Large official-app style SOC ring with voltage and current pills inside."""

    def __init__(self, diameter: int = 356, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._diameter = diameter
        self._soc: int | None = None
        self._voltage: float | None = None
        self._current: float | None = None
        self.setFixedSize(diameter, diameter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_values(self, soc: int | None, voltage: float | None, current: float | None) -> None:
        self._soc = None if soc is None else max(0, min(100, int(soc)))
        self._voltage = voltage
        self._current = current
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        d = min(self.width(), self.height())
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = d / 2.0 - 22.0
        ring = max(14.0, d * 0.046)
        arc_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        start_angle, full_span = 225.0, 270.0

        # quiet scale ticks inside the ring (official app has fine dots/ticks)
        inner_edge = radius - ring / 2.0
        for i in range(1, 45):
            angle = math.radians(start_angle - i * full_span / 45.0)
            r1 = inner_edge - 5.5
            r2 = inner_edge - (10.5 if i % 5 == 0 else 8.0)
            painter.setPen(QPen(QColor(P.faint), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(cx + math.cos(angle) * r1, cy - math.sin(angle) * r1),
                             QPointF(cx + math.cos(angle) * r2, cy - math.sin(angle) * r2))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(P.track), ring, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(arc_rect, int(start_angle * 16), int(-full_span * 16))

        if self._soc is not None:
            grad = QLinearGradient(cx - radius, cy + radius, cx + radius, cy - radius)
            grad.setColorAt(0.0, QColor("#45F0A6"))
            grad.setColorAt(0.48, QColor("#4DE7C1"))
            grad.setColorAt(1.0, QColor("#43B8FF"))
            painter.setPen(QPen(QBrush(grad), ring, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            span = full_span * self._soc / 100.0
            painter.drawArc(arc_rect, int(start_angle * 16), int(-span * 16))
            if span > 0.01:
                end_angle = math.radians(start_angle - span)
                ex = cx + math.cos(end_angle) * radius
                ey = cy - math.sin(end_angle) * radius
                glow = QColor("#8EF5D3")
                glow.setAlpha(65)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(ex, ey), ring * 0.9, ring * 0.9)
                painter.setBrush(QColor("#F2FFFC"))
                painter.drawEllipse(QPointF(ex, ey), ring * 0.28, ring * 0.28)

        painter.setPen(QColor(P.text))
        painter.setFont(UI_FONT(int(d * 0.165), QFont.Weight.DemiBold))
        text = "—" if self._soc is None else f"{self._soc}%"
        painter.drawText(QRectF(cx - d * 0.34, cy - d * 0.225, d * 0.68, d * 0.26),
                         Qt.AlignmentFlag.AlignCenter, text)

        box_w = d * 0.51
        box_h = d * 0.108
        gap = d * 0.022
        top = cy + d * 0.055
        for i, text in enumerate((fnum(self._voltage, 2) + " В", fnum(self._current, 2) + " А")):
            rect = QRectF(cx - box_w / 2.0, top + i * (box_h + gap), box_w, box_h)
            painter.setPen(QPen(QColor("#4DDCBC"), 1.4))
            painter.setBrush(QColor(8, 23, 29, 235))
            painter.drawRoundedRect(rect, box_h / 2.0, box_h / 2.0)
            painter.setPen(QColor(P.text))
            painter.setFont(UI_FONT(int(d * 0.061), QFont.Weight.DemiBold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class MetricTile(Card):
    """Official-app style value tile: caption above, accent value, optional unit/sub."""

    TONES = {"accent": P.accent, "blue": P.blue, "amber": P.amber,
             "danger": P.danger, "text": P.text}

    def __init__(self, caption: str, unit: str = "", tone: str = "accent",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=15, spacing=2)
        self.setMinimumHeight(108)
        self._tone = tone
        self.caption = QLabel(caption)
        self.caption.setObjectName("metricCaption")
        self.caption.setWordWrap(True)
        self.vbox.addWidget(self.caption)
        self.vbox.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("metricValue")
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("metricUnit")
        row.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.vbox.addLayout(row)
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("metricSub")
        self.sub_label.setWordWrap(True)
        self.vbox.addWidget(self.sub_label)
        self.set_value("—", unit, "", tone)

    def set_value(self, value: str, unit: str | None = None, sub: str | None = None,
                  tone: str | None = None) -> None:
        self.value_label.setText(value)
        if unit is not None:
            self.unit_label.setText(unit)
        if sub is not None:
            self.sub_label.setText(sub)
            self.sub_label.setVisible(bool(sub))
        if tone is not None:
            self._tone = tone
        self.value_label.setStyleSheet(f"color: {self.TONES.get(self._tone, P.accent)};")


class FieldRow(QWidget):
    """A single label/value row for the official-app 'Real-time' grid."""

    def __init__(self, caption: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(8)
        self.caption = QLabel(caption)
        self.caption.setObjectName("statusFieldLabel")
        self.value = QLabel("—")
        self.value.setObjectName("statusFieldValue")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.caption, 1)
        lay.addWidget(self.value, 0)
        self.caption.setMinimumWidth(110)

    def set_value(self, text: str, tone: str = "accent") -> None:
        self.value.setText(text)
        colors = {"accent": P.accent, "muted": P.muted, "blue": P.blue, "amber": P.amber,
                  "danger": P.danger, "text": P.text}
        self.value.setStyleSheet(f"color: {colors.get(tone, P.accent)};")


class SlotValueTile(QFrame):
    def __init__(self, number: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("slotTile")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 3, 2)
        lay.setSpacing(10)
        num = QLabel(f"{number:02d}")
        num.setFixedSize(34, 30)
        num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        num.setStyleSheet(
            f"background-color: #123349; border: 1px solid #2B6078; border-radius: 15px; "
            f"color: #9AD7EB; font-size: 12px; font-weight: 650;"
        )
        self.value = QLabel("--")
        self.value.setObjectName("slotValue")
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(num)
        lay.addWidget(self.value, 1)
        self.setMinimumWidth(150)

    def set_value(self, text: str, color: str) -> None:
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {color};")


class SlotsGrid(QWidget):
    """Mobile-style 3x8 grid (4x8 for >24 active cells), column-major like the app."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(24)
        self._grid.setVerticalSpacing(4)
        self._tiles: list[SlotValueTile] = []
        self._total = 0
        self._cols = 3

    def _ensure(self, total: int) -> None:
        cols = 3 if total <= 24 else 4
        if total == self._total and cols == self._cols and self._tiles:
            return
        clear_layout(self._grid)
        self._tiles = []
        self._total = total
        self._cols = cols
        rows = math.ceil(total / cols) if total else 1
        for col in range(cols):
            self._grid.setColumnStretch(col, 1)
        for i in range(total):
            tile = SlotValueTile(i + 1, self)
            row = i % rows
            col = i // rows
            self._grid.addWidget(tile, row, col)
            self._tiles.append(tile)

    def set_values(self, values: list[str], colors: list[str], total: int | None = None) -> None:
        total = total or len(values)
        total = 24 if total <= 24 else 32
        self._ensure(total)
        for i, tile in enumerate(self._tiles):
            tile.set_value(values[i] if i < len(values) else "--",
                           colors[i] if i < len(colors) else P.muted)


class EmptyPanel(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, button_text: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 30, 30, 30)
        root.addStretch(1)
        self.icon = IconBadge(icon_name, P.accent, P.accent_dark, 68, 32)
        root.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignHCenter)
        t = QLabel(title)
        t.setObjectName("placeholderTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(t)
        b = QLabel(text)
        b.setObjectName("placeholderText")
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b.setWordWrap(True)
        b.setMaximumWidth(540)
        root.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        self.button = None
        if button_text:
            self.button = QPushButton(button_text)
            self.button.setObjectName("primary")
            self.button.setIcon(icon("search", P.accent_text))
            self.button.setCursor(Qt.CursorShape.PointingHandCursor)
            root.addSpacing(8)
            root.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addStretch(1)

