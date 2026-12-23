"""Small stroke icons rendered from inline SVG; no external assets needed."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import P

_ICONS: dict[str, str] = {
    "home": '<path d="m3 11 9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><rect x="14" y="14" width="7" height="7" rx="1.6"/>',
    "battery": '<rect x="2.5" y="7" width="16.5" height="10" rx="2.2"/><path d="M22 10.5v3"/><path d="M6.2 10v4M10.2 10v4M14.2 10v4"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m8.8 12 2.3 2.3 4.4-4.6"/>',
    "pulse": '<path d="M3 12h4l2.2-7 4.2 14 2.1-7H21"/>',
    "bluetooth": '<path d="m7 7 10 10-5 5V2l5 5L7 17"/>',
    "refresh": '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/><path d="M6.2 9.2A7 7 0 0 1 17.5 7L20 12"/><path d="M17.8 14.8A7 7 0 0 1 6.5 17L4 12"/>',
    "bolt": '<path d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2z"/>',
    "temp": '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/><path d="M12 9v7"/>',
    "gauge": '<path d="M12 14l4-4"/><path d="M4 18a9 9 0 1 1 16 0"/><path d="M7.5 18h9"/>',
    "capacity": '<rect x="3" y="7" width="16.5" height="10" rx="2.2"/><path d="M22 10.5v3"/><rect x="6" y="10" width="8" height="4" rx="0.8" fill="currentColor" stroke="none"/>',
    "check": '<path d="M22 11.1V12a10 10 0 1 1-5.9-9.1"/><path d="m9 11 3 3L22 4"/>',
    "alert": '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    "lock": '<rect x="4" y="10" width="16" height="11" rx="2.2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/><path d="M12 14v3"/>',
    "wifi": '<path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M2 9a15 15 0 0 1 20 0"/><path d="M8.5 16a5 5 0 0 1 7 0"/><path d="M12 20h.01"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "sliders": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3"/><path d="M1 14h6M9 8h6M17 16h6"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/>',
    "plug": '<path d="M12 22v-5"/><path d="M9 8V2M15 8V2"/><path d="M18 8v5a6 6 0 0 1-12 0V8z"/>',
    "cycles": '<path d="M20 7h-7a5 5 0 0 0-5 5v1"/><path d="m17 4 3 3-3 3"/><path d="M4 17h7a5 5 0 0 0 5-5v-1"/><path d="m7 20-3-3 3-3"/>',
    "thermo": '<path d="M10 14.8V5a2 2 0 1 1 4 0v9.8a4 4 0 1 1-4 0z"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
}


def _svg(name: str, color: str) -> str:
    body = _ICONS[name]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        'fill="none" stroke="' + color + '" stroke-width="1.8" stroke-linecap="round" '
        'stroke-linejoin="round">' + body + '</svg>'
    )


@lru_cache(maxsize=256)
def icon(name: str, color: str = P.text2) -> QIcon:
    if name not in _ICONS:
        raise KeyError(name)
    svg = _svg(name, color).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pix = QPixmap(96, 96)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    renderer.render(painter, QRectF(0, 0, 96, 96))
    painter.end()
    return QIcon(pix)


def pixmap(name: str, color: str = P.text2, size: int = 20) -> QPixmap:
    return icon(name, color).pixmap(size, size)
