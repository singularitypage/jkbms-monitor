"""Onboarding screen and original battery/BLE illustration for JK BMS Monitor."""
from __future__ import annotations

import math
import time
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .icons import icon, pixmap
from .protocol import CellInfo, FrameLayout, active_error_labels
from .theme import P
from .widgets import (
    Callout, Card, IconBadge, Pill, ProgressBar, SegmentedControl, SocGauge, StateBadge,
    StatCard, TrendChart, UI_FONT, fcur, fnum, fpower, fvol,
)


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


class OnboardingArt(QWidget):
    """Original decoration: a battery and a BLE badge drawn with QPainter."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(330, 400)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w * 0.49, h * 0.53
        radius = min(w, h) * 0.43

        # Soft teal glow behind the battery.
        glow = QRadialGradient(QPointF(cx, cy), radius * 1.15)
        glow.setColorAt(0.0, QColor(62, 230, 176, 46))
        glow.setColorAt(0.55, QColor(34, 91, 109, 30))
        glow.setColorAt(1.0, QColor(8, 17, 26, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), radius * 1.15, radius * 1.15)

        # Radio rings, kept very quiet so they don't compete with the battery.
        for frac, alpha in ((0.78, 22), (0.95, 17), (1.12, 11)):
            col = QColor(P.accent)
            col.setAlpha(alpha)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, 1.4))
            p.drawEllipse(QPointF(cx, cy), radius * frac, radius * frac)

        # Battery (slightly rotated).
        p.save()
        p.translate(cx - 6, cy + 20)
        p.rotate(-8)
        body = QRectF(-94, -134, 188, 268)
        body_grad = QLinearGradient(-94, -134, 94, 134)
        body_grad.setColorAt(0.0, QColor("#153243"))
        body_grad.setColorAt(1.0, QColor("#0B1C29"))
        p.setBrush(QBrush(body_grad))
        p.setPen(QPen(QColor("#34677A"), 2.0))
        p.drawRoundedRect(body, 25, 25)
        p.setBrush(QColor("#1A3C4D"))
        p.setPen(QPen(QColor("#3D7686"), 1.6))
        p.drawRoundedRect(QRectF(-36, -151, 72, 24), 8, 8)

        p.setPen(Qt.PenStyle.NoPen)
        for row in range(4):
            for col in range(4):
                x = -77 + col * 40
                y = -111 + row * 57
                cell_rect = QRectF(x, y, 34, 43)
                t = (row * 4 + col) / 15.0
                base = QColor("#2BC8A6")
                far = QColor("#3E9DDB")
                mix = QColor(
                    int(base.red() + (far.red() - base.red()) * t),
                    int(base.green() + (far.green() - base.green()) * t),
                    int(base.blue() + (far.blue() - base.blue()) * t),
                )
                mix.setAlpha(150 + int(60 * math.sin(math.pi * (t * 0.8 + 0.15))))
                p.setBrush(mix)
                p.drawRoundedRect(cell_rect, 6, 6)
                hi = QColor(255, 255, 255, 35)
                p.setBrush(hi)
                p.drawRoundedRect(QRectF(x + 5, y + 5, 24, 4), 2, 2)

        # Little bolt badge overlapping the lip of the battery.
        p.restore()
        bx, by = cx + 74, cy + 151
        p.setPen(Qt.PenStyle.NoPen)
        halo = QColor(P.accent)
        halo.setAlpha(34)
        p.setBrush(halo)
        p.drawEllipse(QPointF(bx, by), 47, 47)
        p.setBrush(QColor(P.accent))
        p.drawEllipse(QPointF(bx, by), 31, 31)
        bolt = pixmap("bolt", P.accent_text, 30)
        p.drawPixmap(int(bx - 15), int(by - 15), bolt)

        # Bluetooth badge top right.
        lx, ly = w * 0.81, h * 0.19
        p.setPen(QPen(QColor("#2B6170"), 1.4))
        p.setBrush(QColor("#102A36"))
        p.drawEllipse(QPointF(lx, ly), 31, 31)
        bt = pixmap("bluetooth", P.accent, 28)
        p.drawPixmap(int(lx - 14), int(ly - 14), bt)
        for span, r, alpha in ((62, 48, 115), (62, 66, 66), (62, 84, 35)):
            p.setPen(QPen(QColor(62, 230, 176, alpha), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(lx - r, ly - r, 2 * r, 2 * r), -31 * 16, -span * 16)

        # Tiny decorative indicator light at the top left.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(P.blue))
        p.drawEllipse(QPointF(w * 0.15, h * 0.20), 4.5, 4.5)
        p.end()


class OnboardingPage(QWidget):
    scanRequested = Signal()
    lastConnectRequested = Signal()
    demoRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        card = Card(padding=0, spacing=0)
        root.addWidget(card)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        card.vbox.addLayout(body)

        left = QWidget()
        col = QVBoxLayout(left)
        col.setContentsMargins(42, 36, 20, 34)
        col.setSpacing(12)
        badge = Pill("ТОЛЬКО ЧТЕНИЕ  ·  BLE GATT", "info", dot=True)
        badge_row = QHBoxLayout()
        badge_row.addWidget(badge)
        badge_row.addStretch(1)
        col.addLayout(badge_row)

        title = QLabel("Подключите JK BMS\nк компьютеру по Bluetooth")
        title.setObjectName("onboardingTitle")
        title.setWordWrap(True)
        col.addWidget(title)
        lead = QLabel("Тот же мониторинг, что в мобильном приложении: заряд, ячейки, токи, "
                      "температуры и пороги защит. Напрямую по BLE, без телефона и облака.")
        lead.setObjectName("onboardingLead")
        lead.setWordWrap(True)
        lead.setMaximumWidth(560)
        col.addWidget(lead)
        col.addSpacing(6)

        steps_host = QWidget()
        steps_layout = QVBoxLayout(steps_host)
        steps_layout.setContentsMargins(0, 0, 0, 0)
        steps_layout.setSpacing(11)
        steps = [
            ("Включите BMS", "Bluetooth-модуль BMS должен быть активен."),
            ("Освободите соединение", "Закройте официальное приложение на телефоне: BMS обычно держит только одно BLE-подключение."),
            ("Найдите устройство", "Нажмите «Найти BMS» и выберите JK-PB…, JK-B… или другое устройство из списка."),
            ("Смотрите телеметрию", "Данные обновляются в реальном времени; журнал и отчёт помогут при отладке."),
        ]
        for i, (step_title, step_body) in enumerate(steps, 1):
            row = QHBoxLayout()
            row.setSpacing(12)
            num = QLabel(str(i))
            num.setFixedSize(25, 25)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(
                f"background-color: #12362F; border: 1px solid #255449; border-radius: 12px; "
                f"color: {P.accent}; font-size: 11px; font-weight: 700;"
            )
            row.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            txt = QVBoxLayout()
            txt.setSpacing(1)
            h = QLabel(step_title)
            h.setStyleSheet("font-size: 13px; font-weight: 650; color: #E4F0F9;")
            b = QLabel(step_body)
            b.setObjectName("stepText")
            b.setWordWrap(True)
            b.setStyleSheet(f"font-size: 12px; color: {P.text2};")
            txt.addWidget(h)
            txt.addWidget(b)
            row.addLayout(txt, 1)
            steps_layout.addLayout(row)
        col.addWidget(steps_host)

        buttons = QHBoxLayout()
        buttons.setSpacing(9)
        self.scan_button = QPushButton(" Найти BMS по Bluetooth")
        self.scan_button.setObjectName("primary")
        self.scan_button.setIcon(icon("search", P.accent_text))
        self.scan_button.setIconSize(QSize(17, 17))
        self.scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_button.clicked.connect(self.scanRequested.emit)
        buttons.addWidget(self.scan_button)
        self.last_button = QPushButton("Подключиться к последнему")
        self.last_button.setObjectName("secondary")
        self.last_button.setIcon(icon("arrow", P.text))
        self.last_button.setIconSize(QSize(15, 15))
        self.last_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.last_button.setVisible(False)
        self.last_button.clicked.connect(self.lastConnectRequested.emit)
        buttons.addWidget(self.last_button)
        buttons.addStretch(1)
        self.demo_button = QPushButton("Демо-режим")
        self.demo_button.setObjectName("quiet")
        self.demo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.demo_button.setToolTip("Посмотреть интерфейс на синтетических данных, не подключаясь к BMS")
        self.demo_button.clicked.connect(self.demoRequested.emit)
        buttons.addWidget(self.demo_button)
        col.addLayout(buttons)

        self.compat = Callout(
            "Совместимость",
            "JK BMS с BLE-протоколом JK02: прошивки 6–10 (JK02_24S) и 11+ (JK02_32S). "
            "Старые JK04 — экспериментально, только данные ячеек. Запись настроек в BMS не выполняется.",
            "info", "info",
        )
        col.addWidget(self.compat)
        col.addStretch(1)
        body.addWidget(left, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 26, 16, 16)
        right_layout.addWidget(OnboardingArt())
        body.addWidget(right, 0)
        right.setFixedWidth(390)

    def set_last_device(self, name: str, address: str) -> None:
        if address:
            short = name if len(name) <= 24 else name[:22] + "…"
            self.last_button.setText(f"К последнему: {short}")
            self.last_button.setVisible(True)
        else:
            self.last_button.setVisible(False)
