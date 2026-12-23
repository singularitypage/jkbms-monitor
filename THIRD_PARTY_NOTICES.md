# Third-party notices

JK BMS Monitor is an independent, open-source, read-only desktop client.
The application is not affiliated with or endorsed by JIKONG / JKBMS.

## Bundled runtime components

| Component | Version used for the build | License | Project |
|---|---:|---|---|
| Qt for Python — PySide6-Essentials / shiboken6 | 6.12.1 | LGPL-3.0 (alternative: GPL-3.0 or Qt commercial) | https://doc.qt.io/qtforpython-6/ |
| Qt 6 libraries and plugins | 6.12.1 | LGPL-3.0 / GPL-3.0 / commercial | https://www.qt.io/ |
| Bleak | 3.1.0 | MIT | https://github.com/hbldh/bleak |
| winrt-runtime and winrt-Windows-* packages | see requirements-lock.txt | MIT | https://github.com/pywinrt/pywinrt |
| Python runtime | 3.12 | PSF License | https://docs.python.org/3/license.html |

The one-folder build redistributes Qt libraries dynamically, without modifications.
The corresponding license texts are provided in the licenses/ directory of the
source tree and of the release archive. Qt source code and licensing information:
https://download.qt.io/official_releases/qt/ and
https://download.qt.io/official_releases/QtForPython/.

Build-time tooling (not part of the runtime feature set): PyInstaller 6.22.3
(GPL-2.0 with the PyInstaller bootloader exception; license text included in
licenses/PyInstaller-COPYING.txt), altgraph, packaging, pefile,
pyinstaller-hooks-contrib, pywin32-ctypes.

## Protocol research

Wire-format facts, offsets and field names were derived from the public
reverse-engineering work of the community, in particular:

- syssi/esphome-jk-bms — https://github.com/syssi/esphome-jk-bms
  (protocol documentation and decoder; GPLv3 project, used as a reference only)
- fl4p/batmon-ha — https://github.com/fl4p/batmon-ha
- baranator/jkbms_brntr — https://github.com/baranator/jkbms_brntr
- jk_bms Rust crate — https://docs.rs/jk_bms/

No upstream source files are distributed in this application. The Python
implementation, UI and assets in this repository are original work released
under the MIT license (see LICENSE).

## Trademarks

JIKONG, JK BMS and JKBMS are names of their respective owner. They are used
here descriptively to identify compatible hardware and protocols only.
