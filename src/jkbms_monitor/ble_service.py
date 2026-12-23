"""Background Bluetooth LE transport for JK BMS (Windows / WinRT via Bleak).

All BLE and asyncio work happens in one dedicated worker thread. Qt signals
marshal scan results, connection state and parsed telemetry back to the UI.
The code never sends register write commands: only 0x97 and 0x96 reads.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from typing import Any

from PySide6.QtCore import QObject, Signal

from .protocol import (
    FrameAssembler, FrameLayout, DeviceInfo, BmsSettings, CellInfo,
    build_device_info_request, build_settings_request,
)

FFE0_SHORT = "ffe0"
FFE1_SHORT = "ffe1"
PROTOCOL_MODES = ("auto", "JK02_32S", "JK02_24S")
SCAN_SECONDS = 7.0


def short_uuid(value: str) -> str:
    """Return the 16-bit short form for standard Bluetooth base UUIDs."""
    u = (value or "").lower().strip("{}")
    if u.startswith("0x"):
        return u[2:]
    compact = u.replace("-", "")
    if len(compact) == 32 and compact.endswith("00001000800000805f9b34fb"):
        return compact[4:8]
    return u


def looks_like_jk_bms(name: str, service_uuids: list[str] | tuple[str, ...]) -> bool:
    n = (name or "").strip().lower()
    if n.startswith(("jk-", "jk_", "jk ", "jikong", "jkbms")) or "jikong" in n:
        return True
    return any(short_uuid(str(u)) in (FFE0_SHORT, FFE1_SHORT) for u in (service_uuids or ()))


def friendly_ble_error(error: BaseException) -> str:
    text = str(error).strip()
    low = text.lower()
    if any(part in low for part in ("access is denied", "access denied", "0x80070005")):
        return "Windows не дала доступ к Bluetooth. Включите Bluetooth и проверьте разрешения для приложения."
    if any(part in low for part in ("radio", "bluetooth is off", "adapter", "not available", "disabled")):
        return "Bluetooth-адаптер недоступен или выключен. Включите его в параметрах Windows и повторите поиск."
    if any(part in low for part in ("not found", "not be found", "unknown device", "unreachable")):
        return "Устройство не найдено. Убедитесь, что BMS включена и находится рядом с ПК, затем обновите поиск."
    if any(part in low for part in ("timeout", "timed out", "0x800705b4")):
        return "Истекло время ожидания. Закройте официальное приложение на телефоне, подойдите ближе к BMS и повторите."
    if any(part in low for part in ("in progress", "busy", "0x800700aa")):
        return "Bluetooth-адаптер занят другим подключением. Отключите телефон от BMS и повторите."
    if any(part in low for part in ("protocol error", "characteristic", "gatt")):
        return "BMS подключилась, но не удалось открыть канал FFE0/FFE1. Проверьте, что это JK BMS с BLE-протоколом JK02."
    return text or error.__class__.__name__


def redacted_frame_hex(frame: bytes) -> str:
    """Hex dump for diagnostics with password/user-data fields zeroed."""
    if len(frame) != 300:
        return frame.hex(" ")
    data = bytearray(frame)
    if data[4] == 0x03:  # device info contains passwords and user strings
        for start, end in ((62, 78), (102, 118), (118, 134), (134, 150)):
            data[start:end] = b"\x00" * (end - start)
    return data.hex(" ")


def _adv_device_dict(addr: str, pair: Any) -> dict[str, Any]:
    dev, adv = pair if isinstance(pair, tuple) and len(pair) == 2 else (pair, None)
    uuids = list(getattr(adv, "service_uuids", None) or getattr(dev, "service_uuids", None) or [])
    name = getattr(adv, "local_name", None) or getattr(dev, "name", None) or ""
    rssi = getattr(adv, "rssi", None)
    if rssi is None:
        rssi = getattr(dev, "rssi", None)
    try:
        rssi_value = int(rssi) if rssi is not None else -127
    except (TypeError, ValueError):
        rssi_value = -127
    address = str(getattr(dev, "address", addr) or addr)
    name_str = str(name or "Без имени")
    return {
        "address": address,
        "name": name_str,
        "rssi": rssi_value,
        "service_uuids": [str(u) for u in uuids],
        "candidate": looks_like_jk_bms(name_str, [str(u) for u in uuids]),
    }


class BleService(QObject):
    """Qt-facing facade for the worker-thread BLE session."""

    scanStarted = Signal()
    scanFinished = Signal()
    devicesUpdated = Signal(object)
    stateChanged = Signal(str, str)
    deviceInfo = Signal(object)
    settings = Signal(object)
    cellInfo = Signal(object)
    log = Signal(str, str)
    ackReceived = Signal(int)
    rssiChanged = Signal(int)
    statsUpdated = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._scan_task: asyncio.Task[Any] | None = None
        self._session_task: asyncio.Task[Any] | None = None
        self._session: _BleSession | None = None
        self._bleak_error: str | None = None
        self._raw_logging = False
        self._closing = False

    # ---- thread / event-loop lifecycle ---------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._thread_entry, name="jkbms-ble", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)
        if self._bleak_error:
            self.log.emit("error", self._bleak_error)

    def _thread_entry(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            import bleak  # noqa: F401  (availability check for UI diagnostics)
        except Exception as exc:  # pragma: no cover - packaging guard
            self._bleak_error = f"Не удалось загрузить Bluetooth-модуль Bleak: {exc}"
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    def _call(self, fn: Any, *args: Any) -> None:
        loop = self._loop
        if loop is not None and loop.is_running() and not self._closing:
            loop.call_soon_threadsafe(fn, *args)

    def shutdown(self) -> None:
        loop = self._loop
        if loop is None or self._closing or not loop.is_running():
            return
        self._closing = True
        try:
            future = asyncio.run_coroutine_threadsafe(self._shutdown_async(), loop)
            future.result(timeout=4.0)
        except Exception:
            pass
        with contextlib.suppress(Exception):
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    async def _shutdown_async(self) -> None:
        for task in (self._scan_task, self._session_task):
            if task is not None and not task.done():
                task.cancel()
        tasks = [t for t in (self._scan_task, self._session_task) if t is not None]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ---- public API (UI thread) -----------------------------------------
    def start_scan(self) -> None:
        self._call(self._begin_scan)

    def connect_device(self, address: str, name: str, protocol_mode: str = "auto") -> None:
        self._call(self._begin_connect, address, name, protocol_mode)

    def disconnect_device(self) -> None:
        self._call(self._begin_disconnect)

    def request_refresh(self) -> None:
        self._call(self._request_refresh)

    def set_protocol_mode(self, mode: str) -> None:
        self._call(self._set_protocol_mode, mode)

    def set_raw_logging(self, enabled: bool) -> None:
        self._raw_logging = bool(enabled)
        self._call(self._set_raw_logging, bool(enabled))

    # ---- worker-thread control functions --------------------------------
    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        task.add_done_callback(self._task_done)
        return task

    def _task_done(self, task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self.log.emit("error", f"Внутренняя ошибка BLE-потока: {exc!r}")

    def _begin_scan(self) -> None:
        if self._scan_task is not None and not self._scan_task.done():
            self._scan_task.cancel()
        self._scan_task = self._spawn(self._scan_coro())

    async def _scan_coro(self) -> None:
        self.scanStarted.emit()
        try:
            if self._bleak_error:
                raise RuntimeError(self._bleak_error)
            from bleak import BleakScanner
            found = await BleakScanner.discover(timeout=SCAN_SECONDS, return_adv=True)
            devices = [_adv_device_dict(str(addr), pair) for addr, pair in (found or {}).items()]
            devices.sort(key=lambda d: (not d["candidate"], -d["rssi"], d["name"].lower()))
            self.devicesUpdated.emit(devices)
            candidates = sum(1 for d in devices if d["candidate"])
            self.log.emit("info", f"Поиск BLE завершён: устройств — {len(devices)}, похожих на JK BMS — {candidates}.")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.log.emit("error", f"Ошибка поиска BLE: {friendly_ble_error(exc)} ({exc})")
            self.devicesUpdated.emit([])
        finally:
            self.scanFinished.emit()

    def _begin_connect(self, address: str, name: str, protocol_mode: str) -> None:
        if self._closing:
            return
        self._spawn(self._connect_lifecycle(address, name, protocol_mode))

    async def _cancel_scan(self) -> None:
        task = self._scan_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._scan_task = None

    async def _connect_lifecycle(self, address: str, name: str, protocol_mode: str) -> None:
        if self._bleak_error:
            self.stateChanged.emit("error", self._bleak_error)
            return
        await self._cancel_scan()
        old = self._session
        if old is not None:
            old.stop()
            old_task = self._session_task
            if old_task is not None and not old_task.done():
                old_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await old_task
        self._session = None
        session = _BleSession(self, address, name, protocol_mode)
        self._session = session
        self._session_task = self._spawn(session.run())

    def _begin_disconnect(self) -> None:
        session = self._session
        task = self._session_task
        if session is not None or (task is not None and not task.done()):
            if session is not None:
                session.stop()
            self._spawn(self._finish_disconnect(session, task))
        else:
            self.stateChanged.emit("disconnected", "")

    async def _finish_disconnect(self, session: Any, task: Any) -> None:
        # Cancel rather than waiting for connect()/backoff: "Отмена" must be immediate.
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if session is not None and self._session is session:
            self._session = None
            self._session_task = None
            self.stateChanged.emit("disconnected", "")
            self.log.emit("info", "Подключение закрыто.")

    def _request_refresh(self) -> None:
        if self._session is not None:
            self._session.request_refresh()

    def _set_protocol_mode(self, mode: str) -> None:
        if self._session is not None:
            self._session.set_protocol_mode(mode)

    def _set_raw_logging(self, enabled: bool) -> None:
        if self._session is not None:
            self._session.raw_logging = enabled


class _BleSession:
    """One user-selected BMS, including reconnect attempts after a drop."""

    MAX_RECONNECT_ATTEMPTS = 4

    def __init__(self, service: BleService, address: str, name: str, protocol_mode: str) -> None:
        self.service = service
        self.address = address
        self.name = name or address
        self.protocol_mode = protocol_mode if protocol_mode in PROTOCOL_MODES else "auto"
        self.protocol: FrameLayout | None = None
        if self.protocol_mode != "auto":
            self.protocol = FrameLayout(self.protocol_mode)
        self.stop_event = asyncio.Event()
        self.disconnected_event = asyncio.Event()
        self.client: Any = None
        self.write_char: Any = None
        self.notify_char: Any = None
        self.write_uses_response = False
        self.assembler = FrameAssembler()
        self.pending: dict[int, bytes] = {}
        self.device_info: DeviceInfo | None = None
        self.last_frame_mono = 0.0
        self.last_cell_mono = 0.0
        self.last_settings_poll_mono = 0.0
        self.last_info_poll_mono = 0.0
        self.last_stats_emit = 0.0
        self.next_rssi_poll = 0.0
        self.rssi_supported = True
        self.refresh_requested = False
        self.raw_logging = service._raw_logging
        self._manual_protocol_override = self.protocol_mode != "auto"
        self._protocol_warning_logged = False
        self.last_cell_time_wall = 0.0

    def stop(self) -> None:
        self.stop_event.set()

    def _emit_state(self, state: str, detail: str = "") -> None:
        self.service.stateChanged.emit(state, detail)

    def _log(self, level: str, message: str) -> None:
        self.service.log.emit(level, message)

    def request_refresh(self) -> None:
        self.refresh_requested = True

    def set_protocol_mode(self, mode: str) -> None:
        if mode not in PROTOCOL_MODES:
            return
        self.protocol_mode = mode
        self.pending.clear()
        self._manual_protocol_override = mode != "auto"
        if self._manual_protocol_override:
            self.protocol = FrameLayout(mode)
        elif self.device_info is not None and self.device_info.layout_hint is not None:
            self.protocol = self.device_info.layout_hint
        else:
            self.protocol = None
        self._protocol_warning_logged = False
        current = self.protocol.value if self.protocol else "авто (ожидание ПО BMS)"
        self._log("info", f"Раскладка кадров: {current}.")
        self.refresh_requested = True

    async def run(self) -> None:
        connected_once = False
        reconnect_attempts = 0
        try:
            while not self.stop_event.is_set():
                self.disconnected_event = asyncio.Event()
                self._emit_state("connecting" if not connected_once else "reconnecting",
                                 f"Подключение к {self.name}…")
                self._log("info", f"Подключение к {self.name} [{self.address}]…")
                try:
                    await self._connect_and_stream()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if self.stop_event.is_set():
                        break
                    self._log("error", f"BLE: {friendly_ble_error(exc)} ({exc})")
                    if not connected_once:
                        self._emit_state("error", friendly_ble_error(exc))
                        return
                    reconnect_attempts += 1
                    if reconnect_attempts > self.MAX_RECONNECT_ATTEMPTS:
                        self._emit_state("error", "Связь с BMS потеряна. Нажмите «Подключить», чтобы повторить.")
                        return
                    delay = min(2 ** (reconnect_attempts - 1), 8)
                    self._emit_state("reconnecting", f"Связь потеряна. Переподключение через {delay} с…")
                    try:
                        await asyncio.wait_for(self.stop_event.wait(), timeout=delay)
                    except TimeoutError:
                        pass
                    continue
                finally:
                    await self._close_client()
                # _connect_and_stream returns normally only after stop_event is set.
                connected_once = True
                if self.stop_event.is_set():
                    break
                reconnect_attempts += 1
                if reconnect_attempts > self.MAX_RECONNECT_ATTEMPTS:
                    self._emit_state("error", "Связь с BMS потеряна. Нажмите «Подключить», чтобы повторить.")
                    return
            if self.stop_event.is_set():
                self._emit_state("disconnected", "")
                self._log("info", "Подключение закрыто.")
        finally:
            await self._close_client()

    async def _connect_and_stream(self) -> None:
        from bleak import BleakClient
        self.assembler = FrameAssembler()
        self.pending.clear()
        self.disconnected_event = asyncio.Event()
        self.device_info = None
        if not self._manual_protocol_override:
            self.protocol = None
        self.client = BleakClient(self.address, disconnected_callback=self._on_disconnected)
        self._log("info", f"Открываю BLE GATT: {self.address}")
        await self.client.connect(timeout=15.0)
        if self.stop_event.is_set():
            return
        self._log("info", "BLE-соединение установлено. Ищу сервис FFE0 и характеристики FFE1…")
        await self._resolve_gatt()
        await self.client.start_notify(self.notify_char, self._on_notify)
        self._log("info", f"Уведомления включены (handle 0x{getattr(self.notify_char, 'handle', 0):04X}).")
        self.last_frame_mono = asyncio.get_running_loop().time()
        self.last_cell_mono = 0.0
        self.last_cell_time_wall = 0.0
        self._emit_state("connected", f"{self.name} · обмен по BLE")
        now = asyncio.get_running_loop().time()
        await self._write(build_device_info_request(), "запрос сведений об устройстве (0x97)")
        self.last_info_poll_mono = now
        try:
            await asyncio.wait_for(self.stop_event.wait(), timeout=0.35)
            return
        except TimeoutError:
            pass
        await self._write(build_settings_request(), "запрос настроек и потока ячеек (0x96)")
        self.last_settings_poll_mono = asyncio.get_running_loop().time()
        self.next_rssi_poll = now + 4.0
        while not self.stop_event.is_set():
            try:
                await asyncio.wait_for(self.disconnected_event.wait(), timeout=0.8)
            except TimeoutError:
                pass
            if self.stop_event.is_set():
                return
            if self.disconnected_event.is_set():
                raise ConnectionError("BLE-соединение разорвано")
            now = asyncio.get_running_loop().time()
            if now - self.last_frame_mono > 22.0:
                raise TimeoutError("BMS не присылает кадры телеметрии более 22 секунд")
            if self.refresh_requested:
                self.refresh_requested = False
                await self._write(build_device_info_request(), "повторный запрос сведений (0x97)")
                await self._write(build_settings_request(), "повторный запрос настроек (0x96)")
                self.last_info_poll_mono = now
                self.last_settings_poll_mono = now
            elif now - self.last_info_poll_mono > 90.0:
                await self._write(build_device_info_request(), "плановый запрос сведений (0x97)")
                self.last_info_poll_mono = now
            if self.last_cell_mono == 0.0:
                # Link is up, but the first stream hasn't arrived: repeat the
                # settings request at a polite interval (it starts the stream).
                if now - self.last_settings_poll_mono > 4.0:
                    await self._write(build_settings_request(), "повторный запуск потока ячеек (0x96)")
                    self.last_settings_poll_mono = now
            elif now - self.last_cell_mono > 5.0 and now - self.last_settings_poll_mono > 4.0:
                await self._write(build_settings_request(), "запрос потока ячеек (0x96)")
                self.last_settings_poll_mono = now
            if now >= self.next_rssi_poll:
                self.next_rssi_poll = now + 5.0
                await self._poll_rssi()
            if now - self.last_stats_emit >= 1.0:
                self.last_stats_emit = now
                self._emit_stats()

    async def _resolve_gatt(self) -> None:
        chars = []
        for service in self.client.services:
            for char in service.characteristics:
                chars.append((service, char))
        notify = None
        write = None
        for service, char in chars:
            uid = short_uuid(str(char.uuid))
            props = {str(p).lower() for p in getattr(char, "properties", []) or []}
            if notify is None and uid == FFE1_SHORT and ({"notify", "indicate"} & props):
                notify = char
            if write is None and uid == FFE1_SHORT and ({"write", "write-without-response"} & props):
                write = char
        if notify is None or write is None:
            # Fallback: some Windows GATT caches expose the pair under service FFE0.
            for service, char in chars:
                if short_uuid(str(service.uuid)) != FFE0_SHORT:
                    continue
                props = {str(p).lower() for p in getattr(char, "properties", []) or []}
                if notify is None and ({"notify", "indicate"} & props):
                    notify = char
                if write is None and ({"write", "write-without-response"} & props):
                    write = char
        if notify is None or write is None:
            listing = "; ".join(
                f"{short_uuid(str(s.uuid))}/{short_uuid(str(c.uuid))} ({','.join(map(str, c.properties))})"
                for s, c in chars[:30]
            )
            raise RuntimeError(f"Не найдены характеристики JK BMS FFE1 (notify/write). GATT: {listing}")
        self.notify_char = notify
        self.write_char = write
        wprops = {str(p).lower() for p in getattr(write, "properties", []) or []}
        self.write_uses_response = "write-without-response" not in wprops
        mode_text = "with response" if self.write_uses_response else "without response"
        self._log("info", f"GATT: запись handle=0x{getattr(write, 'handle', 0):04X}, уведомления handle=0x{getattr(notify, 'handle', 0):04X}; режим записи: {mode_text}.")
        ffe_chars = sum(1 for s, c in chars if short_uuid(str(s.uuid)) == FFE0_SHORT and short_uuid(str(c.uuid)) == FFE1_SHORT)
        self._log("info", f"Найдено характеристик FFE1 в сервисе FFE0: {ffe_chars}; всего характеристик: {len(chars)}.")

    async def _write(self, payload: bytes, description: str) -> None:
        if self.client is None or self.write_char is None:
            raise RuntimeError("BLE-канал ещё не готов")
        response = self.write_uses_response
        try:
            await self.client.write_gatt_char(self.write_char, payload, response=response)
        except Exception:
            if response:
                raise
            # Some firmware only accepts a write-with-response operation.
            await self.client.write_gatt_char(self.write_char, payload, response=True)
            self.write_uses_response = True
        if self.raw_logging:
            self._log("debug", f"TX {description}: {payload.hex(' ')}")
        else:
            self._log("info", f"TX: {description}")

    def _on_disconnected(self, *args: Any) -> None:
        self.disconnected_event.set()

    def _on_notify(self, *args: Any) -> None:
        data = args[-1] if args else b""
        if isinstance(data, bytearray):
            data = bytes(data)
        loop = asyncio.get_running_loop()
        try:
            result = self.assembler.feed(data)
        except Exception as exc:
            self._log("error", f"Ошибка разбора уведомления BLE: {exc!r}")
            return
        if result.bad_checksums:
            self._log("warn", f"Отброшено кадров с неверной контрольной суммой: {result.bad_checksums}. Всего ошибок CRC: {self.assembler.frames_bad}.")
        for status in result.acknowledgements:
            self.service.ackReceived.emit(int(status))
            if status == 1:
                self._log("debug", "BMS подтвердила команду (ACK 0x01).")
            else:
                self._log("warn", f"BMS вернула неожиданный статус ACK: 0x{status:02X}.")
        for frame in result.frames:
            self.last_frame_mono = loop.time()
            self._handle_frame(frame)

    def _handle_frame(self, frame: bytes) -> None:
        ftype = frame[4]
        now_wall = time.time()
        if self.raw_logging:
            self._log("debug", f"RX type=0x{ftype:02X} len={len(frame)}: {redacted_frame_hex(frame)}")
        if ftype == 0x03:
            try:
                info = parse_device_info_safe(frame, now_wall)
            except Exception as exc:
                self._log("warn", f"Не удалось разобрать сведения об устройстве: {exc}")
                return
            self.device_info = info
            self._log("info", f"BMS: {info.model or '—'}, HW {info.hardware_version or '—'}, SW {info.software_version or '—'}.")
            if self.protocol_mode == "auto" and not self._manual_protocol_override:
                hint = info.layout_hint
                if hint is not None and hint != self.protocol:
                    old = self.protocol
                    self.protocol = hint
                    self._log("info", f"Протокол определён по версии ПО: {hint.value}.")
                    if old is not None:
                        self._flush_pending()
                elif hint is None:
                    self._log("warn", f"Не удалось определить раскладку по версии ПО «{info.software_version}». Буду ждать кадр ячеек; при необходимости выберите раскладку вручную в «Диагностике».")
            self.service.deviceInfo.emit(info)
        elif ftype in (0x01, 0x02):
            if self.protocol is None:
                self.pending[ftype] = frame
                if not self._protocol_warning_logged:
                    self._protocol_warning_logged = True
                    self._log("warn", "Кадр данных пришёл до определения протокола — сохранён до выбора раскладки.")
                return
            self._decode_telemetry(ftype, frame, now_wall)
        elif ftype == 0x05:
            self._log("info", "Получен журнал событий BMS (тип 0x05) — в этой версии не отображается.")
        else:
            self._log("warn", f"Неизвестный тип кадра: 0x{ftype:02X}.")

    def _flush_pending(self) -> None:
        pending = list(self.pending.items())
        self.pending.clear()
        for ftype, frame in pending:
            self._decode_telemetry(ftype, frame, time.time())

    def _decode_telemetry(self, ftype: int, frame: bytes, now_wall: float) -> None:
        try:
            if ftype == 0x01:
                if self.protocol is FrameLayout.JK04:
                    if not self._protocol_warning_logged:
                        self._protocol_warning_logged = True
                        self._log("warn", "JK04 (старая прошивка): телеметрия ячеек поддерживается, расшифровка настроек — нет.")
                    return
                parsed = parse_settings_safe(frame, self.protocol, now_wall)
                self.service.settings.emit(parsed)
            elif ftype == 0x02:
                parsed_cell = parse_cell_info_safe(frame, self.protocol, now_wall)
                self.last_cell_mono = asyncio.get_running_loop().time()
                self.last_cell_time_wall = now_wall
                self.service.cellInfo.emit(parsed_cell)
        except Exception as exc:
            current = self.protocol.value if self.protocol else "?"
            self._log("warn", f"Не удалось разобрать кадр типа 0x{ftype:02X} как {current}: {exc}")

    def _emit_stats(self) -> None:
        self.service.statsUpdated.emit({
            "frames_ok": self.assembler.frames_ok,
            "frames_bad": self.assembler.frames_bad,
            "acks_ok": self.assembler.acks_ok,
            "bytes_received": self.assembler.bytes_received,
            "protocol": self.protocol.value if self.protocol else "—",
        })

    async def _poll_rssi(self) -> None:
        if not self.rssi_supported or self.client is None:
            return
        get_rssi = getattr(self.client, "get_rssi", None)
        if get_rssi is None:
            self.rssi_supported = False
            return
        try:
            value = await asyncio.wait_for(get_rssi(), timeout=1.5)
            if value is not None:
                self.service.rssiChanged.emit(int(value))
        except Exception:
            # Not all Windows adapters expose connected-device RSSI; optional.
            self.rssi_supported = False

    async def _close_client(self) -> None:
        client = self.client
        self.client = None
        if client is None:
            self.write_char = None
            self.notify_char = None
            return
        try:
            if getattr(client, "is_connected", False):
                if self.notify_char is not None:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(client.stop_notify(self.notify_char), timeout=2.0)
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(client.disconnect(), timeout=4.0)
        except Exception:
            pass
        finally:
            self.write_char = None
            self.notify_char = None


def parse_device_info_safe(frame: bytes, stamp: float) -> DeviceInfo:
    from .protocol import parse_device_info
    return parse_device_info(frame, stamp)


def parse_settings_safe(frame: bytes, layout: FrameLayout, stamp: float) -> BmsSettings:
    from .protocol import parse_settings
    return parse_settings(frame, layout, stamp)


def parse_cell_info_safe(frame: bytes, layout: FrameLayout, stamp: float) -> CellInfo:
    from .protocol import parse_cell_info
    return parse_cell_info(frame, layout, stamp)
