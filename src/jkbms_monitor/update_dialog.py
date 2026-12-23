"""Fluent dialog for in-app OTA updates (GitHub Releases)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser,
    QVBoxLayout, QWidget,
)

from .icons import icon
from .ota import OtaService, UpdateInfo, UpdateManifest
from .theme import P
from .widgets import Callout, IconBadge, Pill


def _size_text(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} МБ".replace(".", ",")
    if n >= 1024:
        return f"{n / 1024:.0f} КБ"
    return f"{n} Б"


class UpdateDialog(QDialog):
    installRequested = Signal()

    def __init__(self, ota: OtaService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ota = ota
        self._dialog_state = "idle"
        self.setObjectName("updateDialog")
        self.setWindowTitle("Обновления JK BMS Monitor")
        self.setModal(True)
        self.setMinimumWidth(680)
        self.resize(740, 610)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(13)

        head = QHBoxLayout()
        head.setSpacing(13)
        head.addWidget(IconBadge("download", P.accent, P.accent_dark, 52, 26), 0, Qt.AlignmentFlag.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Обновления приложения")
        title.setStyleSheet("font-size: 23px; font-weight: 700; color: #F4FAFD;")
        sub = QLabel(f"OTA через GitHub Releases · текущая версия {ota.current_version}")
        sub.setObjectName("cardSubtitle")
        titles.addWidget(title)
        titles.addWidget(sub)
        head.addLayout(titles, 1)
        root.addLayout(head)

        self.status_frame = QFrame()
        self.status_frame.setObjectName("otaStatusFrame")
        sl = QHBoxLayout(self.status_frame)
        sl.setContentsMargins(14, 10, 14, 10)
        sl.setSpacing(9)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet(f"color: {P.accent}; font-size: 10px; background: transparent;")
        self.status_label = QLabel("Проверяю обновления…")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("font-size: 13px; font-weight: 600;")
        sl.addWidget(self.status_dot)
        sl.addWidget(self.status_label, 1)
        root.addWidget(self.status_frame)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        self.notes_title = QLabel("Что нового")
        self.notes_title.setObjectName("eyebrow")
        root.addWidget(self.notes_title)
        self.notes = QTextBrowser()
        self.notes.setObjectName("releaseNotes")
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(150)
        self.notes.setMaximumHeight(255)
        self.notes.setStyleSheet(
            f"QTextBrowser#releaseNotes {{ background-color: {P.inset}; color: #D6E4EF; "
            f"border: 1px solid {P.border_soft}; border-radius: 12px; padding: 12px; font-size: 13px; }}"
        )
        root.addWidget(self.notes, 1)

        self.release_link = QLabel("")
        self.release_link.setOpenExternalLinks(True)
        self.release_link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.release_link.setStyleSheet(f"color: {P.text2}; font-size: 12px;")
        root.addWidget(self.release_link)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(f"color: {P.amber}; font-size: 12px;")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        hint = QLabel(
            "Обновляется только ПК-приложение. Прошивка BMS и её настройки не изменяются. "
            "Архив проверяется по SHA-256; после согласия приложение закроется, установщик сделает резервную копию "
            "и перезапустит новую версию."
        )
        hint.setObjectName("cardSubtitle")
        hint.setWordWrap(True)
        root.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.check_button = QPushButton("Проверить обновления")
        self.check_button.setObjectName("secondary")
        self.check_button.setIcon(icon("refresh", P.text))
        self.check_button.setIconSize(QSize(15, 15))
        self.check_button.clicked.connect(self._check)
        buttons.addWidget(self.check_button)
        buttons.addStretch(1)
        self.download_button = QPushButton("Скачать обновление")
        self.download_button.setObjectName("secondary")
        self.download_button.setIcon(icon("download", P.text))
        self.download_button.clicked.connect(self._download)
        buttons.addWidget(self.download_button)
        self.install_button = QPushButton("Перезапустить и установить")
        self.install_button.setObjectName("primary")
        self.install_button.setIcon(icon("refresh", P.accent_text))
        self.install_button.clicked.connect(self._install)
        buttons.addWidget(self.install_button)
        close_button = QPushButton("Закрыть")
        close_button.setObjectName("quiet")
        close_button.clicked.connect(self.reject)
        buttons.addWidget(close_button)
        root.addLayout(buttons)

        ota.stateChanged.connect(self._on_state)
        ota.updateAvailable.connect(self._on_available)
        ota.upToDate.connect(self._on_up_to_date)
        ota.checkFailed.connect(self._on_failed)
        ota.downloadProgress.connect(self._on_progress)
        ota.ready.connect(self._on_ready)
        self._sync_buttons()

    # ------------------------------------------------------------------
    def open_and_check(self, check: bool = True) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        if check and self.ota.state not in ("downloading", "extracting", "ready", "installing"):
            self.ota.check_for_updates()

    def _check(self) -> None:
        self.error_label.setVisible(False)
        self.ota.check_for_updates()

    def _download(self) -> None:
        self.error_label.setVisible(False)
        self.ota.download_update()

    def _install(self) -> None:
        self.error_label.setVisible(False)
        if self.ota.launch_installer():
            self.accept()
            self.installRequested.emit()
        else:
            self.error_label.setText(self.ota.last_error)
            self.error_label.setVisible(True)

    # ------------------------------------------------------------------
    def _show_notes(self, manifest: UpdateManifest) -> None:
        self.notes_title.setText(f"Что нового в версии {manifest.version}")
        text = manifest.notes.strip() or "Описание изменений не указано."
        self.notes.setMarkdown(text)
        if manifest.release_url:
            self.release_link.setText(
                f'<a href="{manifest.release_url}" style="color:{P.accent}; text-decoration:none">'
                "Открыть релиз на GitHub →</a>"
            )
            self.release_link.setVisible(True)
        else:
            self.release_link.setVisible(False)

    def _on_state(self, state: str, message: str) -> None:
        self._dialog_state = state
        self.status_label.setText(message)
        color = {"error": P.amber, "ready": P.accent, "installing": P.accent,
                 "available": P.accent, "up_to_date": P.accent}.get(state, P.text2)
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 10px; background: transparent;")
        if state == "downloading":
            self.progress.setVisible(True)
            total = max(self.ota.total, 1)
            self.progress.setRange(0, total)
            self.progress.setValue(self.ota.received)
        elif state in ("checking", "extracting"):
            self.progress.setVisible(True)
            self.progress.setRange(0, 0)
        else:
            self.progress.setVisible(False)
            self.progress.setRange(0, 1)
        if state == "ready":
            self.progress.setVisible(True)
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
        if state == "idle":
            self.notes.setMarkdown("Нажмите «Проверить обновления», чтобы узнать о новой версии.")
        if state == "checking":
            self.notes.setMarkdown("Проверяю манифест на GitHub…")
        if state == "error":
            self.error_label.setText(self.ota.last_error)
            self.error_label.setVisible(bool(self.ota.last_error))
        self._sync_buttons()

    def _on_available(self, info: UpdateInfo) -> None:
        self._show_notes(info.manifest)
        self.status_label.setText(
            f"Доступна версия {info.manifest.version} · {_size_text(info.manifest.size)} · "
            f"установлена {info.current_version}"
        )
        self.error_label.setVisible(False)
        self._sync_buttons()

    def _on_up_to_date(self, info: object) -> None:
        self.notes.setMarkdown(f"У вас установлена последняя версия **{self.ota.current_version}**. "
                               "Когда выйдет новая, она появится здесь.")
        self.release_link.setVisible(False)
        self.error_label.setVisible(False)
        self._sync_buttons()

    def _on_failed(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        self._sync_buttons()

    def _on_progress(self, received: int, total: int) -> None:
        self.progress.setVisible(True)
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(min(received, max(total, 1)))
        if total > 0:
            self.status_label.setText(f"Скачивание обновления… {received * 100 // total} % · "
                                      f"{_size_text(received)} из {_size_text(total)}")

    def _on_ready(self, info: object) -> None:
        self.error_label.setVisible(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.status_label.setText(f"Обновление {self.ota.info.manifest.version if self.ota.info else ''} готово к установке.")
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        state = self.ota.state
        self.check_button.setEnabled(state not in ("checking", "downloading", "extracting", "installing"))
        self.download_button.setVisible(state == "available")
        self.download_button.setEnabled(state == "available")
        ready = state == "ready"
        self.install_button.setVisible(ready)
        self.install_button.setEnabled(ready and self.ota.install_supported)
        if ready and not self.ota.install_supported:
            self.error_label.setText("Установка OTA доступна только из собранного EXE-приложения. "
                                     "В запуске из исходников можно проверить обновление и скачать архив.")
            self.error_label.setVisible(True)
