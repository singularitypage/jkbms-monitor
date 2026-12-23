# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build definition for JK BMS Monitor (Windows x64, one-folder)."""
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
SRC = ROOT / "src"

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[(str(ROOT / "assets" / "app.ico"), "assets")],
    hiddenimports=["jkbms_monitor", "jkbms_monitor.app"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "_pytest"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JkBmsMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "app.ico"),
    version=str(ROOT / "assets" / "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JkBmsMonitor",
)
