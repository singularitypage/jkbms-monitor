"""OTA updater for the desktop application, distributed via GitHub Releases.

Security model:
- manifest and update bundle are fetched over HTTPS (redirects must stay safe),
- the manifest provides a mandatory SHA-256 of the exact update archive,
- archive entries are validated (no traversal/absolute paths) before extraction,
- the running EXE is never overwritten live: a small detached JkBmsUpdater.exe
  waits for exit, makes a backup, overlays files and restarts the app.

This updates JK BMS Monitor itself. It does not flash the BMS firmware.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__

GITHUB_REPO = "singularitypage/jkbms-monitor"
DEFAULT_MANIFEST_URL = f"https://github.com/{GITHUB_REPO}/releases/latest/download/latest.json"
MANIFEST_SCHEMA = 1
_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}\.zip$")


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class UpdateManifest:
    version: str
    asset_name: str
    sha256: str
    size: int
    notes: str
    published_at: str
    download_url: str
    manifest_url: str
    release_url: str = ""


@dataclass(frozen=True)
class UpdateInfo:
    manifest: UpdateManifest
    current_version: str
    manifest_url: str


def parse_version(value: str) -> tuple[int, int, int]:
    m = _VERSION_RE.match((value or "").strip())
    if not m:
        raise ValueError(f"Некорректная версия: {value!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def manifest_url_from_env() -> str:
    override = os.environ.get("JKBMS_OTA_MANIFEST_URL", "").strip()
    if override:
        return override
    return DEFAULT_MANIFEST_URL


def manifest_from_dict(data: object, manifest_url: str) -> UpdateManifest:
    if not isinstance(data, dict):
        raise ManifestError("Манифест обновления должен быть JSON-объектом")
    if data.get("schema") != MANIFEST_SCHEMA:
        raise ManifestError(f"Неподдерживаемая схема манифеста: {data.get('schema')!r}")
    version = str(data.get("version", "")).strip()
    try:
        parse_version(version)
    except ValueError as exc:
        raise ManifestError(str(exc)) from None
    asset = str(data.get("asset_name", "")).strip()
    if not _ASSET_RE.match(asset) or "/" in asset or "\\" in asset or ".." in asset:
        raise ManifestError("Недопустимое имя архива обновления")
    sha = str(data.get("sha256", "")).strip().lower()
    if not _SHA_RE.match(sha):
        raise ManifestError("В манифесте отсутствует корректный SHA-256 обновления")
    try:
        size = int(data.get("size", 0))
    except (TypeError, ValueError):
        raise ManifestError("Некорректный размер архива обновления") from None
    if size <= 0:
        raise ManifestError("Размер архива обновления должен быть больше нуля")
    notes = str(data.get("notes", "") or "")
    published = str(data.get("published_at", "") or "")
    release_url = str(data.get("release_url", "") or "")
    if release_url and not release_url.startswith("https://github.com/"):
        release_url = ""
    # latest/download/latest.json + asset_name resolves through GitHub's
    # /releases/latest/download/<asset> route and through a local test server.
    download_url = urllib.parse.urljoin(manifest_url, urllib.parse.quote(asset))
    if urllib.parse.urlparse(download_url).scheme not in ("https", "http"):
        raise ManifestError("Некорректный URL архива обновления")
    return UpdateManifest(version, asset, sha, size, notes, published, download_url,
                          manifest_url, release_url)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_zip_entry(info: zipfile.ZipInfo) -> None:
    name = info.filename.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ManifestError("Архив обновления содержит абсолютный путь")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ManifestError("Архив обновления содержит недопустимый путь (..)")
    # A leading slash, drive prefix, or symlink mode is rejected above / here.
    mode = info.external_attr >> 16
    if (mode & 0o170000) == 0o120000:
        raise ManifestError("Архив обновления не должен содержать символические ссылки")


def safe_extract_update(zip_path: str | Path, destination: str | Path) -> Path:
    """Extract an OTA archive into an empty destination with traversal checks."""
    destination = Path(destination).resolve()
    dest_resolved = destination
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ManifestError(f"Повреждённый файл в архиве обновления: {bad}")
        for info in zf.infolist():
            _validate_zip_entry(info)
        for info in zf.infolist():
            target = (destination / info.filename.replace("\\", "/")).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ManifestError("Архив обновления пытается выйти за пределы папки установки")
        destination.mkdir(parents=True, exist_ok=True)
        for info in zf.infolist():
            zf.extract(info, destination)
    if not (destination / "JkBmsMonitor.exe").is_file() or not (destination / "_internal").is_dir():
        raise ManifestError("Архив не является OTA-обновлением JK BMS Monitor")
    return destination


def _network_message(reply: QNetworkReply, status: int | None) -> str:
    if status == 404:
        return "Релиз с обновлением ещё не опубликован на GitHub."
    if status in (403, 429):
        return "GitHub временно ограничил частоту запросов. Попробуйте позже."
    text = reply.errorString().strip()
    return f"Нет связи с GitHub: {text or ('HTTP ' + str(status))}"


class OtaService(QObject):
    stateChanged = Signal(str, str)          # state, human message
    updateAvailable = Signal(object)         # UpdateInfo
    upToDate = Signal(object)                # UpdateInfo | None
    checkFailed = Signal(str)
    downloadProgress = Signal(int, int)      # received, total
    ready = Signal(object)                   # UpdateInfo (staging_dir is an attribute)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self.current_version = __version__
        self.manifest_url = manifest_url_from_env()
        self.info: UpdateInfo | None = None
        self.staging_dir: str | None = None
        self.state = "idle"
        self.message = ""
        self.received = 0
        self.total = 0
        self.last_error = ""
        self._check_reply: QNetworkReply | None = None
        self._download_reply: QNetworkReply | None = None
        self._file = None
        self._download_path: Path | None = None
        self._install_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None
        data_override = os.environ.get("JKBMS_OTA_DATA_DIR", "").strip()
        data_root = (Path(data_override) if data_override else
                     (Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "JKBmsMonitor"))
        self._updates_dir = data_root / "updates"
        self._install_allowed = self._install_dir is not None or os.environ.get("JKBMS_OTA_ALLOW_SOURCE_INSTALL") == "1"

    # ------------------------------------------------------------------
    def _set_state(self, state: str, message: str) -> None:
        self.state = state
        self.message = message
        self.stateChanged.emit(state, message)

    @property
    def install_supported(self) -> bool:
        return bool(self._install_allowed)

    def check_for_updates(self, *, silent: bool = False) -> None:
        if self._check_reply is not None or self.state == "downloading":
            return
        self.last_error = ""
        self._set_state("checking", "Проверяю обновления на GitHub…")
        req = QNetworkRequest(QUrl(self.manifest_url))
        req.setRawHeader(b"User-Agent", f"JkBmsMonitor/{self.current_version}".encode())
        req.setRawHeader(b"Cache-Control", b"no-cache")
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setMaximumRedirectsAllowed(5)
        req.setTransferTimeout(20000)
        self._check_reply = self.nam.get(req)
        self._check_reply.finished.connect(lambda r=self._check_reply: self._on_check_finished(r))

    def _on_check_finished(self, reply: QNetworkReply | None) -> None:
        if reply is None or reply is not self._check_reply:
            return
        self._check_reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        try:
            error = reply.error()
            payload = bytes(reply.readAll())
        finally:
            reply.deleteLater()
        if error != QNetworkReply.NetworkError.NoError or status not in (200, 203):
            msg = _network_message(reply, status)
            self.last_error = msg
            self._set_state("error", msg)
            self.checkFailed.emit(msg)
            return
        try:
            data = json.loads(payload.decode("utf-8-sig"))
            manifest = manifest_from_dict(data, self.manifest_url)
        except Exception as exc:
            msg = f"Некорректный манифест обновления: {exc}"
            self.last_error = msg
            self._set_state("error", msg)
            self.checkFailed.emit(msg)
            return
        try:
            newer = is_newer(manifest.version, self.current_version)
        except ValueError as exc:
            msg = str(exc)
            self.last_error = msg
            self._set_state("error", msg)
            self.checkFailed.emit(msg)
            return
        if not newer:
            self.info = None
            self._set_state("up_to_date", f"Установлена последняя версия {self.current_version}.")
            self.upToDate.emit(None)
            return
        self.info = UpdateInfo(manifest, self.current_version, self.manifest_url)
        self._set_state("available", f"Доступна новая версия {manifest.version}.")
        self.updateAvailable.emit(self.info)

    # ------------------------------------------------------------------
    def download_update(self) -> None:
        if self.info is None or self._download_reply is not None or self.state == "downloading":
            return
        info = self.info
        self._updates_dir.mkdir(parents=True, exist_ok=True)
        self._download_path = self._updates_dir / f"{info.manifest.version}-update.zip.part"
        self.staging_dir = None
        try:
            self._file = open(self._download_path, "wb")
        except Exception as exc:
            msg = f"Не удалось открыть файл загрузки: {exc}"
            self.last_error = msg
            self._set_state("error", msg)
            self.checkFailed.emit(msg)
            return
        self.received = 0
        self.total = info.manifest.size
        self._set_state("downloading", f"Скачивание обновления {info.manifest.version}…")
        req = QNetworkRequest(QUrl(info.manifest.download_url))
        req.setRawHeader(b"User-Agent", f"JkBmsMonitor/{self.current_version}".encode())
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setMaximumRedirectsAllowed(5)
        req.setTransferTimeout(180000)
        reply = self.nam.get(req)
        self._download_reply = reply
        reply.readyRead.connect(lambda r=reply: self._on_download_ready(r))
        reply.downloadProgress.connect(self._on_download_progress)
        reply.finished.connect(lambda r=reply: self._on_download_finished(r))

    def _on_download_ready(self, reply: QNetworkReply) -> None:
        if reply is not self._download_reply or self._file is None:
            return
        chunk = bytes(reply.readAll())
        if chunk:
            try:
                self._file.write(chunk)
            except Exception:
                pass

    def _on_download_progress(self, received: int, total: int) -> None:
        self.received = int(received)
        if total and total > 0:
            self.total = int(total)
        self.downloadProgress.emit(self.received, self.total)

    def _fail_download(self, msg: str) -> None:
        self.last_error = msg
        if self._file is not None:
            try:
                self._file.close()
            except Exception:
                pass
            self._file = None
        if self._download_path is not None:
            try:
                self._download_path.unlink(missing_ok=True)
            except Exception:
                pass
        self._download_reply = None
        self._set_state("error", msg)
        self.checkFailed.emit(msg)

    def _on_download_finished(self, reply: QNetworkReply | None) -> None:
        if reply is None or reply is not self._download_reply:
            return
        self._download_reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.error()
        try:
            chunk = bytes(reply.readAll())
            if chunk and self._file is not None:
                self._file.write(chunk)
        except Exception:
            pass
        try:
            if self._file is not None:
                self._file.close()
        except Exception:
            pass
        self._file = None
        reply.deleteLater()
        if error != QNetworkReply.NetworkError.NoError or status not in (200, 203):
            msg = _network_message(reply, status)
            self._fail_download(msg)
            return
        info = self.info
        if info is None or self._download_path is None:
            self._fail_download("Внутренняя ошибка: нет данных обновления.")
            return
        try:
            actual_size = self._download_path.stat().st_size
            if actual_size != info.manifest.size:
                raise ManifestError(f"Размер загруженного архива {actual_size} байт не совпадает с манифестом "
                                    f"({info.manifest.size} байт)")
            actual_sha = sha256_file(self._download_path)
            if actual_sha.lower() != info.manifest.sha256.lower():
                raise ManifestError("SHA-256 загруженного архива не совпадает с манифестом — обновление отклонено")
            staging = self._updates_dir / f"staging-{info.manifest.version}"
            if staging.exists():
                shutil.rmtree(staging)
            self._set_state("extracting", "Проверяю и распаковываю обновление…")
            safe_extract_update(self._download_path, staging)
            self.staging_dir = str(staging)
            try:
                self._download_path.unlink(missing_ok=True)
            except Exception:
                pass
            self._set_state("ready", f"Обновление {info.manifest.version} загружено и проверено.")
            self.ready.emit(info)
        except Exception as exc:
            self._fail_download(f"Проверка обновления не пройдена: {exc}")

    # ------------------------------------------------------------------
    def launch_installer(self) -> bool:
        """Start the detached updater; caller must close the app afterwards."""
        if not self.staging_dir or self.info is None or not self._install_allowed or self._install_dir is None:
            self.last_error = "Установка OTA доступна только из собранной Windows-версии приложения."
            self.checkFailed.emit(self.last_error)
            return False
        staging = Path(self.staging_dir)
        if not (staging / "JkBmsMonitor.exe").is_file() or not (staging / "_internal").is_dir():
            self.last_error = "Папка обновления неполная. Скачайте обновление заново."
            self.checkFailed.emit(self.last_error)
            return False
        updater = self._install_dir / "JkBmsUpdater.exe"
        if not updater.is_file():
            self.last_error = "Не найден JkBmsUpdater.exe рядом с приложением. Обновите вручную из GitHub Releases."
            self.checkFailed.emit(self.last_error)
            return False
        try:
            temp_dir = Path(tempfile.mkdtemp(prefix="jkbms-ota-"))
            updater_copy = temp_dir / "JkBmsUpdater.exe"
            shutil.copy2(updater, updater_copy)
            log_path = self._updates_dir.parent / "updater.log"
            backup_root = self._updates_dir.parent / "backups"
            cmd = [str(updater_copy), "--pid", str(os.getpid()), "--source", str(staging),
                   "--target", str(self._install_dir), "--exe", "JkBmsMonitor.exe",
                   "--version", self.info.manifest.version, "--from-version", self.current_version,
                   "--backup-root", str(backup_root), "--log", str(log_path)]
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen(cmd, cwd=str(temp_dir), close_fds=True, creationflags=flags)
            self._set_state("installing", "Перезапуск для установки обновления…")
            return True
        except Exception as exc:
            self.last_error = f"Не удалось запустить установщик: {exc}"
            self.checkFailed.emit(self.last_error)
            self._set_state("error", self.last_error)
            return False
