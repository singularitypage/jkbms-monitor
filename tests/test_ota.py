"""OTA manifest, download, zip-safety, and transactional updater tests."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402

from jkbms_monitor.ota import (  # noqa: E402
    ManifestError, OtaService, is_newer, manifest_from_dict, parse_version, safe_extract_update,
    sha256_file,
)
import updater  # noqa: E402


def _zip_build(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)


class PureOtaTest(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(parse_version("v2.0.0"), (2, 0, 0))
        self.assertTrue(is_newer("2.1.0", "2.0.0"))
        self.assertTrue(is_newer("2.0.1", "2.0.0"))
        self.assertFalse(is_newer("2.0.0", "2.0.0"))
        self.assertFalse(is_newer("1.9.9", "2.0.0"))
        for bad in ("", "two", "2.0", "2.0.0.1", "2.0.0-rc1"):
            with self.assertRaises(ValueError):
                parse_version(bad)

    def test_manifest_validation_and_asset_url(self):
        base = "https://github.com/singularitypage/jkbms-monitor/releases/latest/download/latest.json"
        data = {"schema": 1, "version": "3.0.0", "asset_name": "JkBmsMonitor-3.0.0-update.zip",
                "sha256": "a" * 64, "size": 123456, "notes": "hello"}
        m = manifest_from_dict(data, base)
        self.assertEqual(m.version, "3.0.0")
        self.assertEqual(m.download_url, "https://github.com/singularitypage/jkbms-monitor/releases/latest/download/JkBmsMonitor-3.0.0-update.zip")
        for key, value in (("schema", 2), ("version", "bad"), ("sha256", "zz"), ("size", 0),
                           ("asset_name", "../evil.zip"), ("asset_name", "a/b.zip")):
            bad = dict(data)
            bad[key] = value
            with self.assertRaises(ManifestError, msg=key):
                manifest_from_dict(bad, base)

    def test_safe_extract_accepts_one_folder_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            z = base / "update.zip"
            _zip_build(z, {"JkBmsMonitor.exe": b"exe", "_internal/data.bin": b"data"})
            out = safe_extract_update(z, base / "staging")
            self.assertTrue((out / "JkBmsMonitor.exe").is_file())
            self.assertEqual((out / "_internal/data.bin").read_bytes(), b"data")

    def test_safe_extract_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            z = base / "evil.zip"
            _zip_build(z, {"JkBmsMonitor.exe": b"exe", "_internal/x": b"x", "../outside.txt": b"no"})
            with self.assertRaises(ManifestError):
                safe_extract_update(z, base / "staging")
            self.assertFalse((base / "outside.txt").exists())

    def test_safe_extract_requires_app_root(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            z = base / "wrong.zip"
            _zip_build(z, {"docs/readme.txt": b"no app here"})
            with self.assertRaises(ManifestError):
                safe_extract_update(z, base / "staging")

    def test_sha256(self):
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"JK BMS Monitor")
            name = fh.name
        try:
            self.assertEqual(sha256_file(name), hashlib.sha256(b"JK BMS Monitor").hexdigest())
        finally:
            os.unlink(name)


class UpdaterUnitTest(unittest.TestCase):
    def _make_app(self, root: Path, name: str, exe_bytes: bytes, data: bytes) -> Path:
        p = root / name
        (p / "_internal").mkdir(parents=True)
        (p / "JkBmsMonitor.exe").write_bytes(exe_bytes)
        (p / "_internal/data.txt").write_bytes(data)
        return p

    def test_overlay_backup_and_version_marker(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = self._make_app(base, "app", b"old exe", b"old data")
            source = self._make_app(base, "stage", b"new exe", b"new data")
            (source / "_internal/newfile.txt").write_text("new file", encoding="utf-8")
            backups = base / "backups"
            backup = updater.apply_update(source, target, backups_root=backups)
            self.assertEqual((target / "JkBmsMonitor.exe").read_bytes(), b"new exe")
            self.assertEqual((target / "_internal/data.txt").read_bytes(), b"new data")
            self.assertTrue((target / "_internal/newfile.txt").exists())
            self.assertEqual((backup / "JkBmsMonitor.exe").read_bytes(), b"old exe")
            self.assertEqual((backup / "_internal/data.txt").read_bytes(), b"old data")

    def test_invalid_source_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = self._make_app(base, "app", b"old", b"old")
            bad = base / "bad"
            bad.mkdir()
            with self.assertRaises(ValueError):
                updater.apply_update(bad, target)

    def test_cli_no_restart_writes_marker_and_prunes_backups(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = self._make_app(base, "app", b"old", b"old")
            source = self._make_app(base, "stage", b"new", b"new")
            log = base / "updater.log"
            backups = base / "backups"
            # updater.main routes backups via LOCALAPPDATA; call apply_update + marker logic via CLI with env.
            old_local = os.environ.get("LOCALAPPDATA")
            os.environ["LOCALAPPDATA"] = str(base)
            try:
                rc = updater.main(["--pid", "0", "--source", str(source), "--target", str(target),
                                   "--version", "9.9.9", "--from-version", "1.0.0",
                                   "--log", str(log), "--no-restart"])
            finally:
                if old_local is None:
                    os.environ.pop("LOCALAPPDATA", None)
                else:
                    os.environ["LOCALAPPDATA"] = old_local
            self.assertEqual(rc, 0)
            self.assertEqual((target / "JkBmsMonitor.exe").read_bytes(), b"new")
            marker = json.loads((target / ".ota-version").read_text(encoding="utf-8"))
            self.assertEqual(marker["version"], "9.9.9")
            self.assertFalse(source.exists())
            self.assertTrue(log.exists())


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class OtaServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication(["jkbms-ota-test"])

    def _wait_signal(self, signal, action, timeout=6000) -> None:
        loop = QEventLoop()
        signal.connect(loop.quit)
        QTimer.singleShot(0, action)
        QTimer.singleShot(timeout, loop.quit)
        loop.exec()
        try:
            signal.disconnect(loop.quit)
        except Exception:
            pass

    def test_check_download_and_sha256_rejection_with_one_service(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            z = base / "JkBmsMonitor-99.0.0-update.zip"
            _zip_build(z, {"JkBmsMonitor.exe": b"new exe", "_internal/data.bin": b"new"})
            manifest = {"schema": 1, "version": "99.0.0", "asset_name": z.name,
                        "sha256": sha256_file(z), "size": z.stat().st_size,
                        "notes": "Test update notes", "published_at": "2026-12-24T00:00:00Z"}
            (base / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(base)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            old_env = os.environ.get("JKBMS_OTA_MANIFEST_URL")
            os.environ["JKBMS_OTA_MANIFEST_URL"] = f"http://127.0.0.1:{server.server_port}/latest.json"
            svc = None
            try:
                svc = OtaService()
                svc.current_version = "2.0.0"
                svc._updates_dir = base / "updates"
                found = {}
                svc.updateAvailable.connect(lambda info: found.setdefault("info", info))
                svc.checkFailed.connect(lambda msg: found.setdefault("error", msg))
                self._wait_signal(svc.updateAvailable, svc.check_for_updates)
                self.assertIn("info", found, found.get("error"))
                self.assertEqual(found["info"].manifest.version, "99.0.0")
                self.assertEqual(svc.state, "available")
                ready = {}
                svc.ready.connect(lambda info: ready.setdefault("info", info))
                svc.checkFailed.connect(lambda msg: ready.setdefault("error", msg))
                self._wait_signal(svc.ready, svc.download_update, 9000)
                self.assertIn("info", ready, ready.get("error"))
                self.assertEqual(svc.state, "ready")
                self.assertTrue((Path(svc.staging_dir) / "JkBmsMonitor.exe").is_file())
                self.assertTrue((Path(svc.staging_dir) / "_internal/data.bin").is_file())

                # Second check on the SAME OtaService: corrupt hash must stop installation.
                manifest["sha256"] = "0" * 64
                (base / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
                errors = {}
                svc.checkFailed.connect(lambda msg: errors.setdefault("msg", msg))
                self._wait_signal(svc.updateAvailable, svc.check_for_updates)
                self.assertEqual(svc.state, "available")
                loop = QEventLoop()

                def stop_on_error(st, _msg):
                    if st == "error":
                        loop.quit()

                svc.stateChanged.connect(stop_on_error)
                QTimer.singleShot(0, svc.download_update)
                QTimer.singleShot(9000, loop.quit)
                loop.exec()
                try:
                    svc.stateChanged.disconnect(stop_on_error)
                except Exception:
                    pass
                self.assertEqual(svc.state, "error")
                self.assertIn("SHA-256", errors.get("msg", ""))
                self.assertIsNone(svc.staging_dir)
                # never leave an unverified .part file for updater installation
                self.assertFalse(list((base / "updates").glob("*.part")))
            finally:
                if svc is not None:
                    for rep in (svc._check_reply, svc._download_reply):
                        if rep is not None:
                            rep.abort()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
                if old_env is None:
                    os.environ.pop("JKBMS_OTA_MANIFEST_URL", None)
                else:
                    os.environ["JKBMS_OTA_MANIFEST_URL"] = old_env


if __name__ == "__main__":
    unittest.main()
