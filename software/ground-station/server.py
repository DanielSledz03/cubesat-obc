"""SilesiaSat1 Ground Station v3 — ESP32 USB/JSONL <-> WebSocket gateway.

Targets SilesiaSat1 ESP32 CAN Gateway Mission v2 + OBC Mission v2.
Run locally with: python -m uvicorn server:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import os
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

BASE = Path(__file__).resolve().parent
FRONTEND = BASE / "frontend"
DATA = BASE / "data"
SESSIONS = DATA / "sessions"
PHOTOS = DATA / "photos"
SESSIONS.mkdir(parents=True, exist_ok=True)
PHOTOS.mkdir(parents=True, exist_ok=True)
BAUD = 921600  # fastest hardware-verified T08 USB-UART profile
MAX_PHOTO_BYTES = 262144  # ESP32 gateway v1 limit, not OBC protocol's theoretical limit
COMMAND_NAMES = (
    "ping", "get_status", "set_mode", "set_blackout", "take_photo", "dump_logs",
    "set_battery_mv", "set_auto_photo", "get_photo", "arm_camera",
)
MODE_NAMES = {1: "BENCH", 2: "AUTONOMOUS", 3: "SAFE"}
CSV_FIELDS = ["timestamp", "type", "sensor", "value", "x", "y", "z", "adc", "seq", "payload"]


def load_firmware_config() -> dict[str, Any]:
    """Read mission timing from the checked-out STM32 config when available.

    The fallback values are the values verified in cubesat_soft/Core/Inc/obc_config.h.
    Keeping the source and availability in the snapshot prevents the UI from
    presenting a guessed orbit as live telemetry.
    """
    path = Path(os.environ.get(
        "SILESIASAT_OBC_CONFIG",
        str(BASE.parent / "cubesat_soft" / "Core" / "Inc" / "obc_config.h"),
    ))
    names = {
        "orbit_ms": ("OBC_ORBIT_PERIOD_MS", 90000),
        "contact_window_ms": ("OBC_CONTACT_WINDOW_MS", 20000),
        "photo_at_ms": ("OBC_PHOTO_AT_MS", 45000),
        "ntc_period_ms": ("OBC_NTC_PERIOD_MS", 1000),
        "imu_period_ms": ("OBC_IMU_PERIOD_MS", 1000),
        "heartbeat_period_ms": ("OBC_HEARTBEAT_PERIOD_MS", 1000),
        "status_period_ms": ("OBC_STATUS_PERIOD_MS", 5000),
    }
    text = ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        pass
    values: dict[str, int] = {}
    read_all = bool(text)
    for output, (macro, fallback) in names.items():
        match = re.search(rf"^\s*#define\s+{re.escape(macro)}\s+(\d+)(?:U|UL)?\b", text, re.M)
        values[output] = int(match.group(1)) if match else fallback
        read_all = read_all and match is not None
    return {
        **values,
        "safe_battery_threshold_mv": 3300,
        "safe_temperature_adc_threshold": 830,
        "camera_boot_ms": 2000,
        "camera_reply_timeout_ms": 10000,
        "source": str(path) if read_all else "wartości awaryjne Mission v2",
        "source_live": read_all,
    }


FIRMWARE_CONFIG = load_firmware_config()
PROTOCOL_GAPS = [
    {"key": "raw_can", "label": "Surowe ramki CAN", "required":
     "Gateway ESP32: komunikat can_frame z id, dlc, data_hex, direction i timestamp_ms."},
    {"key": "safe_reason", "label": "Trwała przyczyna SAFE", "required":
     "OBC status: safe_reason_code; obecnie przyczynę można znać tylko, gdy zdarzenie odebrano w tej sesji."},
    {"key": "eps", "label": "Rzeczywista telemetria EPS", "required":
     "Nowe ramki napięcia, prądu, SOC i stanu ładowania. battery_sim_mv nie jest pomiarem."},
]


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def finite_float(value: Any) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError, OverflowError):
        return None


def as_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str) and value.lower().startswith("0x"):
            return int(value, 16)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def parse_kv(line: str) -> dict[str, str]:
    return dict(re.findall(r"([A-Za-z_][A-Za-z_0-9]*)\s*=\s*([^\s|]+)", line))


class PhotoReceiver:
    """Strict in-order JPEG reassembly; never publish incomplete/unverified JPEG."""

    def __init__(self) -> None:
        self.active_id: int | None = None
        self.size = 0
        self.expected_seq = 0
        self.data = bytearray()
        self.error: str | None = None
        self.last_file: str | None = None
        self.last_complete: float | None = None
        self.started_at: float | None = None
        self.first_chunk_at: float | None = None
        self.last_stats: dict[str, Any] | None = None

    def reset_active(self) -> None:
        self.active_id = None
        self.size = 0
        self.expected_seq = 0
        self.data.clear()
        self.started_at = None
        self.first_chunk_at = None

    def progress(self) -> dict[str, Any]:
        elapsed = time.time() - self.started_at if self.active_id is not None and self.started_at else None
        rate = len(self.data) / elapsed if elapsed and elapsed > 0 else None
        return {"active": self.active_id is not None, "photo_id": self.active_id,
                "received": len(self.data), "size": self.size,
                "expected_seq": self.expected_seq, "error": self.error,
                "last_file": self.last_file, "last_complete": self.last_complete,
                "started_at": self.started_at, "elapsed_s": elapsed, "rate_bps": rate,
                "last_stats": self.last_stats}

    def handle(self, packet: dict[str, Any]) -> str | None:
        kind = str(packet.get("type", ""))
        photo_id = as_int(packet.get("photo_id"), -1)
        if kind == "photo_meta":
            size = as_int(packet.get("size"), -1)
            if not 1 <= photo_id <= 65535 or not 4 <= size <= MAX_PHOTO_BYTES:
                self.error = "Nieprawidłowa metadana JPEG (ID lub rozmiar)"
                self.reset_active()
                return self.error
            if self.active_id == photo_id and self.size == size:
                return f"JPEG #{photo_id}: ponowione META, odebrano {len(self.data)}/{size} B"
            self.reset_active()
            # ESP32 ACK is sent before Python confirms a write. Joining mid-transfer
            # cannot reconstruct already ACKed bytes without a protocol revision.
            if as_int(packet.get("next_seq"), 0) != 0:
                self.error = "Odbiornik dołączył w połowie transferu; potrzebne nowe pobranie zdjęcia"
                return self.error
            self.error = None
            self.active_id, self.size = photo_id, size
            self.started_at = time.time()
            return f"Rozpoczęto odbiór JPEG #{photo_id} ({size} B)"
        if kind == "photo_chunk":
            if self.active_id != photo_id:
                return None
            seq = as_int(packet.get("seq"), -1)
            offset = as_int(packet.get("offset"), -1)
            hex_value = packet.get("hex", "")
            if seq != self.expected_seq or offset != len(self.data) or not isinstance(hex_value, str):
                self.error = f"JPEG #{photo_id}: nieciągła sekwencja przy {seq}"
                self.reset_active()
                return self.error
            try:
                piece = bytes.fromhex(hex_value)
            except ValueError:
                piece = b""
            if not 1 <= len(piece) <= 6 or len(piece) != min(6, self.size - offset):
                self.error = f"JPEG #{photo_id}: niepoprawny fragment {seq}"
                self.reset_active()
                return self.error
            self.data.extend(piece)
            if self.first_chunk_at is None:
                self.first_chunk_at = time.time()
            self.expected_seq += 1
            return None  # Do not spam the console with thousands of 6-byte packets.
        if kind == "photo_end":
            if self.active_id != photo_id or as_int(packet.get("size"), -1) != self.size:
                self.error = f"JPEG #{photo_id}: END bez kompletnego transferu"
                self.reset_active()
                return self.error
            payload = bytes(self.data)
            if len(payload) != self.size or not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9"):
                self.error = f"JPEG #{photo_id}: niekompletny lub niepoprawny plik"
                self.reset_active()
                return self.error
            self.last_complete = time.time()
            duration = max(.001, self.last_complete - (self.started_at or self.last_complete))
            stats = {"photo_id": photo_id, "size": len(payload), "transfer_s": duration,
                     "rate_bps": len(payload) / duration, "completed_at": iso_now()}
            existing = sorted(PHOTOS.glob(f"photo_{photo_id}_*.jpg"))
            if existing:
                try:
                    same = next((path for path in existing if path.read_bytes() == payload), None)
                except OSError:
                    same = None
                if same is None:
                    self.error = f"JPEG #{photo_id}: kolizja ID z inną zawartością"
                    self.reset_active()
                    return self.error
                filename = same.name
                stats.update({"filename": filename, "duplicate_delivery": True})
                self.last_file = filename
                self.last_stats = stats
                self.error = None
                self.reset_active()
                return f"JPEG #{photo_id}: potwierdzono ponowione dostarczenie bez duplikowania pliku"
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"photo_{photo_id}_{stamp}.jpg"
            stats["filename"] = filename
            try:
                tmp = PHOTOS / (filename + ".part")
                tmp.write_bytes(payload)
                os.replace(tmp, PHOTOS / filename)
                metadata_tmp = PHOTOS / (filename + ".json.part")
                metadata_tmp.write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")
                os.replace(metadata_tmp, PHOTOS / (filename + ".json"))
            except OSError as exc:
                self.error = f"Błąd zapisu JPEG: {exc}"
                self.reset_active()
                return self.error
            self.last_file = filename
            self.last_stats = stats
            self.error = None
            self.reset_active()
            return f"Zapisano JPEG #{photo_id}: {filename} ({len(payload)} B)"
        return None


class TelemetryState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._event_id = 0
        self.link = {"mode": "disconnected", "connected": False, "port": None, "baud": BAUD, "error": None}
        self.temperatures = {k: {"value": None, "adc": None, "seq": None, "time": None} for k in ("mcu", "sd")}
        self.imu = {k: {"x": None, "y": None, "z": None, "seq": None, "time": None} for k in ("acc", "gyro")}
        self.heartbeat = {"uptime_s": None, "seq": None, "mode": None, "flags": None, "version": None, "time": None}
        self.imu_status = {"state": None, "address": None, "who_am_i": None, "errors": None, "time": None}
        self.mission = {"mode": None, "mode_name": None, "contact": None, "sd_ready": None,
                        "eeprom_ready": None, "camera_state": None, "imu_state": None,
                        "battery_sim_mv": None, "blackout": None, "auto_photo_enabled": None,
                        "mode_since_uptime_s": None, "orbit_anchor_uptime_s": None,
                        "orbit_number_known": False, "safe_reason": None, "time": None}
        self.relay = {"on": None, "armed": None, "source": None, "status": None, "time": None}
        self.can_diag: dict[str, Any] = {"state": None, "rx_missed": None, "rx_overrun": None,
                                         "bus_errors": None, "tx_failed": None, "time": None}
        self.counters = {"hello": 0, "ack": 0}
        self.history = {k: deque(maxlen=480) for k in ("mcu", "sd")}
        self.logs: deque[dict[str, Any]] = deque(maxlen=300)
        self.events: deque[dict[str, Any]] = deque(maxlen=80)
        self.eeprom: deque[dict[str, Any]] = deque(maxlen=512)
        self.responses: deque[dict[str, Any]] = deque(maxlen=24)
        self.camera = {"stage_code": 0, "stage": "OFF", "result": 0, "reason_code": 0,
                       "reason": "NONE", "detail": 0, "started_at": None,
                       "completed_at": None, "elapsed_s": None, "error": None, "time": None}
        self.camera_history: deque[dict[str, Any]] = deque(maxlen=80)
        self.packet_counts: dict[str, int] = {}
        self.raw_frames: deque[dict[str, Any]] = deque(maxlen=200)
        self.capabilities: set[str] = set()
        self.protocol: str | None = None
        self.session_file: Path | None = None
        self.last_data_time: float | None = None
        self.mission_clock: dict[str, Any] | None = None
        self.operations: deque[dict[str, Any]] = deque(maxlen=24)
        self.photo = PhotoReceiver()
        self._event("system", "Stacja gotowa. Wybierz ESP32 lub tryb demo.")

    def _event(self, kind: str, message: str) -> None:
        self._event_id += 1
        self.logs.append({"id": self._event_id, "time": datetime.now().strftime("%H:%M:%S"),
                          "kind": kind, "text": str(message)[:500]})

    def log(self, kind: str, message: str) -> None:
        with self.lock:
            self._event(kind, message)

    def set_link(self, mode: str, connected: bool, port: str | None = None, error: str | None = None) -> None:
        with self.lock:
            self.link = {"mode": mode, "connected": connected, "port": port, "baud": BAUD, "error": error}
            if not connected:
                self.capabilities.clear()
            self._event("system", f"Łącze: {mode}" + (f" ({port})" if port else "") + (f" — {error}" if error else ""))

    def start_session(self, mode: str) -> None:
        with self.lock:
            self.capabilities = set(COMMAND_NAMES) if mode == "demo" else set()
            self.protocol = "demo" if mode == "demo" else None
            self.counters = {"hello": 0, "ack": 0}
            self.last_data_time = None
            self.mission_clock = None
            self.operations.clear()
            self.history = {k: deque(maxlen=480) for k in ("mcu", "sd")}
            self.temperatures = {k: {"value": None, "adc": None, "seq": None, "time": None} for k in ("mcu", "sd")}
            self.imu = {k: {"x": None, "y": None, "z": None, "seq": None, "time": None} for k in ("acc", "gyro")}
            self.heartbeat = {"uptime_s": None, "seq": None, "mode": None, "flags": None, "version": None, "time": None}
            self.imu_status = {"state": None, "address": None, "who_am_i": None, "errors": None, "time": None}
            self.mission = {"mode": None, "mode_name": None, "contact": None, "sd_ready": None,
                            "eeprom_ready": None, "camera_state": None, "imu_state": None,
                            "battery_sim_mv": None, "blackout": None, "auto_photo_enabled": None,
                            "mode_since_uptime_s": None, "orbit_anchor_uptime_s": None,
                            "orbit_number_known": False, "safe_reason": None, "time": None}
            self.relay = {"on": None, "armed": None, "source": None, "status": None, "time": None}
            self.can_diag = {"state": None, "rx_missed": None, "rx_overrun": None,
                             "bus_errors": None, "tx_failed": None, "time": None}
            self.eeprom.clear()
            self.events.clear()
            self.responses.clear()
            self.camera = {"stage_code": 0, "stage": "OFF", "result": 0, "reason_code": 0,
                           "reason": "NONE", "detail": 0, "started_at": None,
                           "completed_at": None, "elapsed_s": None, "error": None, "time": None}
            self.camera_history.clear()
            self.packet_counts = {}
            self.raw_frames.clear()
            self.photo = PhotoReceiver()
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            self.session_file = SESSIONS / f"session_{mode}_{stamp}.csv"
            with self.session_file.open("w", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow(CSV_FIELDS)
            self._event("system", f"Nowa sesja: {self.session_file.name}")

    def _record(self, kind: str, sensor: str = "", value: Any = "", x: Any = "", y: Any = "",
                z: Any = "", adc: Any = "", seq: Any = "", payload: Any = None) -> None:
        if not self.session_file:
            return
        try:
            with self.session_file.open("a", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow([iso_now(), kind, sensor, value, x, y, z, adc, seq,
                                             json.dumps(payload, ensure_ascii=False, separators=(",", ":"))])
        except OSError as exc:
            self._event("error", f"CSV: {exc}")

    def _update_operation(self, orbit: int, status: str, photo_id: int | None = None) -> None:
        if orbit < 0:
            return
        item = next((entry for entry in self.operations if entry.get("orbit_number") == orbit), None)
        if item is None:
            item = {"orbit_number": orbit, "status": status, "photo_id": photo_id,
                    "confirmed_by_obc": True, "updated_at": iso_now()}
            self.operations.append(item)
        else:
            item.update(status=status, updated_at=iso_now())
            if photo_id:
                item["photo_id"] = photo_id

    def ingest(self, packet: dict[str, Any], raw_line: str | None = None) -> None:
        kind = str(packet.get("type", "unknown"))
        now = time.time()
        with self.lock:
            self.packet_counts[kind] = self.packet_counts.get(kind, 0) + 1
            if kind not in {"photo_chunk", "heartbeat", "ntc", "imu"}:
                # High-frequency telemetry is in CSV and dashboard, not a scrolling terminal flood.
                self._event("rx", raw_line if raw_line is not None else json.dumps(packet, ensure_ascii=False))
            if kind in {"ntc", "imu", "heartbeat", "hello", "ack", "imu_status", "obc_status",
                        "mission_time", "photo_status"}:
                self.last_data_time = now
            if kind == "ntc":
                sensor = str(packet.get("sensor", "")).lower()
                value = finite_float(packet.get("value"))
                if sensor not in self.temperatures or value is None:
                    return
                self.temperatures[sensor] = {"value": value, "adc": packet.get("adc"),
                                             "seq": packet.get("seq"), "time": now}
                self.history[sensor].append({"t": int(now * 1000), "v": round(value, 4)})
                self._record(kind, sensor=sensor, value=value, adc=packet.get("adc"), seq=packet.get("seq"), payload=packet)
            elif kind == "imu":
                sensor = str(packet.get("sensor", "")).lower()
                axes = [finite_float(packet.get(x)) for x in ("x", "y", "z")]
                if sensor not in self.imu or any(x is None for x in axes):
                    return
                x, y, z = axes
                self.imu[sensor] = {"x": x, "y": y, "z": z, "seq": packet.get("seq"), "time": now}
                self._record(kind, sensor=sensor, x=x, y=y, z=z, seq=packet.get("seq"), payload=packet)
            elif kind == "heartbeat":
                mode = packet.get("mode")
                previous_mode = self.mission.get("mode")
                self.heartbeat = {"uptime_s": packet.get("uptime_s"), "seq": packet.get("seq"),
                                  "mode": mode, "flags": packet.get("flags"),
                                  "version": packet.get("version"), "time": now}
                if as_int(mode, -1) in MODE_NAMES:
                    self.mission["mode"] = as_int(mode)
                    self.mission["mode_name"] = MODE_NAMES[as_int(mode)]
                    if previous_mode is not None and previous_mode != as_int(mode):
                        uptime = finite_float(packet.get("uptime_s"))
                        self.mission["mode_since_uptime_s"] = uptime
                        self.mission["orbit_anchor_uptime_s"] = uptime if as_int(mode) == 2 else None
                        self.mission["orbit_number_known"] = as_int(mode) == 2
                        if as_int(mode) != 3:
                            self.mission["safe_reason"] = None
                flags = as_int(packet.get("flags"), 0)
                self.mission["blackout"] = bool(flags & 0x08)
                self._record(kind, value=packet.get("uptime_s"), seq=packet.get("seq"), payload=packet)
            elif kind == "hello":
                self.counters["hello"] = as_int(packet.get("count"), self.counters["hello"] + 1)
                self._record(kind, value=self.counters["hello"], payload=packet)
            elif kind == "ack":
                self.counters["ack"] = as_int(packet.get("count"), self.counters["ack"] + 1)
                self._record(kind, value=self.counters["ack"], payload=packet)
            elif kind == "imu_status":
                self.imu_status = {"state": packet.get("state"), "address": packet.get("address"),
                                   "who_am_i": packet.get("who_am_i"), "errors": packet.get("errors"), "time": now}
                self._record(kind, value=packet.get("state"), payload=packet)
            elif kind == "obc_status":
                self.mission.update({k: packet.get(k) for k in ("mode", "mode_name", "contact", "sd_ready",
                                                                     "eeprom_ready", "camera_state", "imu_state", "battery_sim_mv")})
                self.mission["time"] = now
                self._record(kind, payload=packet)
            elif kind == "mission_time":
                orbit_number = max(0, as_int(packet.get("orbit_number"), 0))
                orbit_second = min(89, max(0, as_int(packet.get("orbit_second"), 0)))
                self.mission_clock = {"orbit_number": orbit_number, "orbit_second": orbit_second,
                                      "received_at": now}
                self.mission["contact"] = bool(packet.get("contact"))
                self.mission["auto_photo_enabled"] = bool(packet.get("auto_photo_enabled"))
                self.mission["blackout"] = bool(packet.get("forced_blackout"))
                self.mission["pending_photos"] = max(0, as_int(packet.get("pending_photos"), 0))
                self.mission["time"] = now
                self._record(kind, value=orbit_number, payload=packet)
            elif kind == "photo_status":
                status_code = as_int(packet.get("status"), 0)
                orbit_number = max(0, as_int(packet.get("orbit_number"), 0))
                photo_id = max(0, as_int(packet.get("photo_id"), 0))
                status_names = {1: "scheduled", 2: "in_progress", 3: "pending_transmission",
                                4: "completed", 5: "error"}
                if status_code in status_names:
                    self._update_operation(orbit_number, status_names[status_code], photo_id or None)
                self._record(kind, value=status_code, payload=packet)
            elif kind == "mission_event":
                event = {**packet, "time": iso_now()}
                self.events.append(event)
                self._event("event", f"OBC: {packet.get('name', 'EVENT')} — {packet.get('value', '')}")
                self._record(kind, value=packet.get("code"), payload=packet)
                code = as_int(packet.get("code"), -1)
                value = as_int(packet.get("value"), 0)
                event_mode = as_int(packet.get("mode"), -1)
                if event_mode in MODE_NAMES:
                    self.mission["mode"] = event_mode
                    self.mission["mode_name"] = MODE_NAMES[event_mode]
                if code == 2:
                    uptime = finite_float(self.heartbeat.get("uptime_s"))
                    self.mission["mode_since_uptime_s"] = uptime
                    if as_int(packet.get("mode"), -1) == 2:
                        self.mission["orbit_anchor_uptime_s"] = uptime
                        self.mission["orbit_number_known"] = uptime is not None
                elif code == 3:  # value is HAL_GetTick() at contact opening
                    boundary = value / 1000.0
                    old_anchor = finite_float(self.mission.get("orbit_anchor_uptime_s"))
                    if old_anchor is None:
                        self.mission["orbit_anchor_uptime_s"] = boundary
                        self.mission["orbit_number_known"] = False
                    else:
                        orbit_s = FIRMWARE_CONFIG["orbit_ms"] / 1000.0
                        cycle = max(0, round((boundary - old_anchor) / orbit_s))
                        self.mission["orbit_anchor_uptime_s"] = boundary - cycle * orbit_s
                elif code == 4:  # close happens exactly contact_window_ms after epoch
                    boundary = (value - FIRMWARE_CONFIG["contact_window_ms"]) / 1000.0
                    old_anchor = finite_float(self.mission.get("orbit_anchor_uptime_s"))
                    if old_anchor is None:
                        self.mission["orbit_anchor_uptime_s"] = boundary
                        self.mission["orbit_number_known"] = False
                    else:
                        orbit_s = FIRMWARE_CONFIG["orbit_ms"] / 1000.0
                        cycle = max(0, round((boundary - old_anchor) / orbit_s))
                        self.mission["orbit_anchor_uptime_s"] = boundary - cycle * orbit_s
                elif code == 8:
                    self.mission["safe_reason"] = "Przekroczona temperatura MCU"
                elif code == 12:
                    self.mission["safe_reason"] = f"Niskie symulowane napięcie ({value} mV)"
            elif kind == "relay" and packet.get("name") == "camera":
                self.relay.update({k: packet.get(k) for k in ("on", "armed", "source", "status")})
                self.relay["time"] = now
                self._record(kind, payload=packet)
            elif kind == "can_diag":
                self.can_diag.update({k: packet.get(k) for k in ("state", "rx_missed", "rx_overrun", "bus_errors", "tx_failed")})
                self.can_diag["time"] = now
                self._record(kind, payload=packet)
            elif kind == "can_frame":
                frame = {**packet, "time": iso_now()}
                self.raw_frames.append(frame)
                self._record(kind, payload=packet)
            elif kind == "camera_diag":
                previous_started = self.camera.get("started_at")
                stage_code = as_int(packet.get("stage_code"), 0)
                item = {**packet, "time": iso_now(), "received_at": now}
                self.camera_history.append(item)
                if stage_code == 1:
                    previous_started = now
                completed = now if stage_code in (13, 14) else self.camera.get("completed_at")
                elapsed = completed - previous_started if completed and previous_started else None
                self.camera.update({
                    "stage_code": stage_code, "stage": packet.get("stage", "UNKNOWN"),
                    "result": packet.get("result"), "reason_code": packet.get("reason_code"),
                    "reason": packet.get("reason"), "detail": packet.get("detail"),
                    "started_at": previous_started, "completed_at": completed,
                    "elapsed_s": elapsed, "error": packet.get("reason") if stage_code == 14 else None,
                    "time": now,
                })
                self._record(kind, value=stage_code, payload=packet)
            elif kind == "ready":
                self.protocol = "SilesiaSat1-Mission-v2"
            elif kind == "capabilities":
                raw = packet.get("commands", [])
                if isinstance(raw, list):
                    self.capabilities = set(map(str, raw)) & set(COMMAND_NAMES)
                self.protocol = str(packet.get("protocol", "unknown"))
                self._event("system", "Protokół ESP32: " + self.protocol)
            elif kind == "command_queued":
                self._record(kind, payload=packet)
            elif kind == "response":
                self.responses.append({**packet, "time": iso_now()})
                self._event("response", f"{packet.get('id', '?')}: {packet.get('status', '?')} — {packet.get('message', '')}")
                self._record(kind, payload=packet)
                if packet.get("status") == "ok" and packet.get("message") in ("CAMERA_ARMED", "CAMERA_DISARMED_OFF"):
                    armed = packet["message"] == "CAMERA_ARMED"
                    self.relay["armed"] = armed
                    if not armed:
                        self.relay["on"] = False
                    self.relay["time"] = now
                if packet.get("status") == "ok" and packet.get("op") == "set_auto_photo":
                    self.mission["auto_photo_enabled"] = bool(as_int(packet.get("value"), 0))
                # GET_STATUS answers carry useful flags that are absent from HEARTBEAT.
                if packet.get("op") == "get_status" and packet.get("status") == "ok":
                    m = as_int(packet.get("mode"), -1)
                    if m in MODE_NAMES:
                        self.mission["mode"] = m
                        self.mission["mode_name"] = MODE_NAMES[m]
                    for key in ("contact", "sd_ready", "eeprom_ready", "imu_ready"):
                        if key in packet:
                            if key == "imu_ready":
                                self.mission["imu_state"] = 1 if packet[key] else 0
                            else:
                                self.mission[key] = packet[key]
                    self.mission["time"] = now
            elif kind == "eeprom_record":
                item = {**packet, "time": iso_now()}
                self.eeprom.append(item)
                if not packet.get("valid", False):
                    self._event("error", f"EEPROM slot {packet.get('slot')}: błąd CRC")
                self._record(kind, value=packet.get("event"), seq=packet.get("seq"), payload=packet)
            elif kind in ("photo_meta", "photo_chunk", "photo_end"):
                message = self.photo.handle(packet)
                if message:
                    self._event("error" if self.photo.error else "photo", message)
                if kind == "photo_end":
                    self._record(kind, value=packet.get("photo_id"), payload=packet)
            elif kind in ("error", "ntc_error", "orphan_response"):
                self._event("error", f"{kind}: {packet.get('message', packet)}")
                self._record(kind, payload=packet)

    def ingest_line(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        if line.startswith("{"):
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    self.ingest(item, line)
                    return
            except (json.JSONDecodeError, ValueError):
                pass
        # Compatibility with v2-era text firmware.
        fields = parse_kv(line)
        m = re.match(r"^\[NTC\s+(MCU|SD)\]\s*([-+]?\d+(?:\.\d+)?)\s*C\b", line, re.I)
        if m:
            self.ingest({"type": "ntc", "sensor": m.group(1).lower(), "value": float(m.group(2)),
                         "adc": as_int(fields["ADC"]) if "ADC" in fields else None}, line)
            return
        m = re.match(r"^\[(ACC|GYRO)\]", line, re.I)
        if m:
            axes = {axis.lower(): float(v) for axis, v in re.findall(r"\b([XYZ])\s*=\s*([-+]?\d+(?:\.\d+)?)", line)}
            if all(k in axes for k in ("x", "y", "z")):
                self.ingest({"type": "imu", "sensor": m.group(1).lower(), **axes}, line)
                return
        if line.startswith("[HEARTBEAT]"):
            self.ingest({"type": "heartbeat", "uptime_s": as_int(fields.get("uptime")),
                         "mode": as_int(fields.get("mode")), "flags": as_int(fields.get("flags")),
                         "seq": as_int(fields.get("seq")), "version": as_int(fields.get("ver"))}, line)
            return
        if line.startswith("[IMU STATUS]"):
            self.ingest({"type": "imu_status", "state": as_int(fields.get("state")),
                         "address": as_int(fields.get("I2C")), "who_am_i": as_int(fields.get("WHO")),
                         "errors": as_int(fields.get("errors"))}, line)
            return
        if line.startswith("[CAN RX]") and "HELLO!" in line:
            self.ingest({"type": "hello", "count": as_int(fields.get("count"), self.counters["hello"] + 1)}, line)
            return
        if line.startswith("[CAN TX]") and "ACK" in line:
            self.ingest({"type": "ack", "count": as_int(fields.get("queued"), self.counters["ack"] + 1)}, line)
            return
        self.log("rx", line)

    def _orbit_status(self) -> dict[str, Any]:
        mode = as_int(self.mission.get("mode"), -1)
        now = time.time()
        result: dict[str, Any] = {
            "available": False, "source": "unavailable", "orbit_number": None,
            "number_known": False, "predicted": False, "predicted_contact": None,
            "elapsed_ms": None, "progress": None, "contact_remaining_ms": None,
            "next_contact_ms": None, "next_photo_ms": None, "orbit_second": None,
            "telemetry_age_s": None, "link_state": "usb_disconnected", "message": "USB rozłączone",
        }
        if not self.link.get("connected"):
            return result
        age = now - self.last_data_time if self.last_data_time else None
        result["telemetry_age_s"] = age
        can_state = self.can_diag.get("state")
        if can_state is not None and as_int(can_state, 1) != 1:
            result.update(link_state="can_failure", message="Awaria CAN — brak synchronizacji z OBC")
        elif age is not None and age > 3.5:
            result.update(link_state="stale_telemetry", message="Brak aktualnej telemetrii OBC")
        else:
            result.update(link_state="live", message="Telemetria OBC aktualna")
        if mode != 2 or not self.mission_clock:
            return result
        orbit_ms = FIRMWARE_CONFIG["orbit_ms"]
        contact_ms = FIRMWARE_CONFIG["contact_window_ms"]
        photo_at_ms = FIRMWARE_CONFIG["photo_at_ms"]
        sync_age = max(0.0, now - float(self.mission_clock["received_at"]))
        base_total = (max(1, as_int(self.mission_clock["orbit_number"], 1)) - 1) * orbit_ms
        base_total += as_int(self.mission_clock["orbit_second"], 0) * 1000
        elapsed_total_ms = base_total + int(sync_age * 1000)
        elapsed_ms = elapsed_total_ms % orbit_ms
        orbit_number = elapsed_total_ms // orbit_ms + 1
        predicted_contact = elapsed_ms < contact_ms and not bool(self.mission.get("blackout"))
        next_photo_ms = photo_at_ms - elapsed_ms if elapsed_ms < photo_at_ms else orbit_ms - elapsed_ms + photo_at_ms
        link_state = result["link_state"]
        message = result["message"]
        if link_state != "can_failure" and (not predicted_contact or bool(self.mission.get("blackout"))):
            link_state = "simulated_blackout"
            message = "Symulowany brak łączności — pozycja przewidywana"
        predicted = sync_age > 1.5 or link_state != "live"
        result.update({
            "available": True, "source": "obc_mission_time" if not predicted else "predicted_from_obc_sync",
            "orbit_number": orbit_number, "number_known": True, "elapsed_ms": elapsed_ms,
            "orbit_second": elapsed_ms // 1000, "progress": elapsed_ms / orbit_ms,
            "contact_remaining_ms": max(0, contact_ms - elapsed_ms) if predicted_contact else 0,
            "next_contact_ms": orbit_ms - elapsed_ms,
            "next_photo_ms": next_photo_ms, "predicted": predicted,
            "predicted_contact": predicted_contact, "link_state": link_state, "message": message,
        })
        return result

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {"type": "snapshot", "time": int(time.time() * 1000), "link": dict(self.link),
                    "temperatures": {k: dict(v) for k, v in self.temperatures.items()},
                    "imu": {k: dict(v) for k, v in self.imu.items()},
                    "heartbeat": dict(self.heartbeat), "imu_status": dict(self.imu_status),
                    "mission": dict(self.mission), "relay": dict(self.relay), "can_diag": dict(self.can_diag),
                    "counters": dict(self.counters), "history": {k: list(v) for k, v in self.history.items()},
                    "logs": list(self.logs)[-100:], "events": list(self.events)[-40:],
                    "eeprom": list(self.eeprom)[-120:], "responses": list(self.responses)[-12:],
                    "capabilities": sorted(self.capabilities), "protocol": self.protocol,
                    "photo": self.photo.progress(), "camera": dict(self.camera),
                    "camera_history": list(self.camera_history)[-30:],
                    "packet_counts": dict(self.packet_counts), "raw_frames": list(self.raw_frames),
                    "orbit": self._orbit_status(), "firmware_config": dict(FIRMWARE_CONFIG),
                    "operations": list(self.operations),
                    "protocol_gaps": list(PROTOCOL_GAPS),
                    "session": self.session_file.name if self.session_file else None,
                    "last_data_time": self.last_data_time}


state = TelemetryState()


class DeviceController:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.reader: threading.Thread | None = None
        self.device: Any = None
        self.mode = "disconnected"

    def _stop_locked(self) -> None:
        self.stop.set()
        if self.device is not None:
            try:
                self.device.close()  # Unblock readline before join.
            except Exception:
                pass
        if self.reader and self.reader.is_alive():
            self.reader.join(timeout=1.0)
        self.device = None
        self.reader = None
        self.mode = "disconnected"

    def disconnect(self) -> None:
        with self.lock:
            self._stop_locked()
            state.set_link("disconnected", False)

    def connect_demo(self) -> None:
        with self.lock:
            self._stop_locked()
            self.stop = threading.Event()
            state.start_session("demo")
            state.set_link("demo", True)
            self.mode = "demo"
            self.reader = threading.Thread(target=self._demo_loop, args=(self.stop,), daemon=True)
            self.reader.start()

    def connect_serial(self, port: str) -> None:
        if serial is None:
            raise ValueError("Brak pyserial. Uruchom START_MAC.command.")
        if not port.startswith("/dev/cu.") and not port.startswith("COM"):
            raise ValueError("Wybierz port /dev/cu.* lub COM.*")
        if list_ports is None or port not in {p.device for p in list_ports.comports()}:
            raise ValueError("Port nie występuje na liście wykrytych urządzeń USB")
        with self.lock:
            self._stop_locked()
            try:
                device = serial.Serial(port, BAUD, timeout=0.25, write_timeout=0.5)
            except Exception as exc:
                state.set_link("error", False, port, str(exc))
                raise ValueError(f"Otwarcie USB nie powiodło się: {exc}") from exc
            self.stop = threading.Event()
            self.device = device
            self.mode = "serial"
            state.start_session("serial")
            state.set_link("serial", True, port)
            self.reader = threading.Thread(target=self._serial_loop, args=(device, self.stop, port), daemon=True)
            self.reader.start()

    def _serial_loop(self, device: Any, stop: threading.Event, port: str) -> None:
        while not stop.is_set():
            try:
                raw = device.readline()
                if raw:
                    if len(raw) > 16384:
                        state.log("error", "Zbyt długa linia USB")
                        continue
                    state.ingest_line(raw.decode("utf-8", errors="replace"))
            except Exception as exc:
                if not stop.is_set():
                    state.set_link("error", False, port, f"Utrata USB: {exc}")
                return

    def _demo_loop(self, stop: threading.Event) -> None:
        n = 0
        while not stop.is_set():
            t = float(n)
            state.ingest({"type": "heartbeat", "uptime_s": 1320 + n, "seq": n % 256,
                          "mode": state.mission.get("mode") or 1, "flags": 0, "version": 1})
            if as_int(state.mission.get("mode"), 1) == 2:
                anchor = finite_float(state.mission.get("orbit_anchor_uptime_s"))
                elapsed = max(0, int((1320 + n) - (anchor if anchor is not None else 1320)))
                phase = elapsed % 90
                state.ingest({"type": "mission_time", "orbit_number": elapsed // 90 + 1,
                              "orbit_second": phase, "contact": phase < 20,
                              "auto_photo_enabled": True, "forced_blackout": False,
                              "camera_active": False, "pending_photos": 0})
            state.ingest({"type": "ntc", "sensor": "mcu", "value": round(21.1 + .32 * math.sin(t / 35), 2), "adc": 2230, "seq": n % 256})
            state.ingest({"type": "ntc", "sensor": "sd", "value": round(22.4 + .5 * math.sin(t / 42), 2), "adc": 2170, "seq": n % 256})
            state.ingest({"type": "imu", "sensor": "acc", "x": round(.014 * math.sin(t / 7), 5), "y": round(.012 * math.cos(t / 9), 5), "z": .999, "seq": n % 256})
            state.ingest({"type": "imu", "sensor": "gyro", "x": round(.16 * math.sin(t / 5), 3), "y": .07, "z": .03, "seq": n % 256})
            if n % 3 == 0:
                state.ingest({"type": "hello", "count": n // 3 + 1})
                state.ingest({"type": "ack", "count": n // 3 + 1})
            if n % 5 == 0:
                state.ingest({"type": "imu_status", "state": 1, "address": 0x6B, "who_am_i": 0x6B, "errors": 0})
                with state.lock:
                    state.mission.update({"mode": state.mission.get("mode") or 1,
                                          "mode_name": MODE_NAMES.get(state.mission.get("mode") or 1, "BENCH"),
                                          "sd_ready": False, "eeprom_ready": True,
                                          "imu_state": 1, "camera_state": 0,
                                          "battery_sim_mv": state.mission.get("battery_sim_mv") or 3800,
                                          "contact": not getattr(self, "demo_blackout", False),
                                          "time": time.time()})
            n += 1
            stop.wait(1.0)

    def command(self, request: "CommandRequest") -> str:
        with self.lock:
            if self.mode not in ("serial", "demo"):
                raise ValueError("Brak aktywnego połączenia")
            name = request.name
            if name not in COMMAND_NAMES:
                raise ValueError("Nieobsługiwana komenda")
            if name not in state.snapshot()["capabilities"]:
                raise ValueError("ESP32 nie ogłosił obsługi tej komendy — zresetuj ESP32, aby ponowić handshake")
            payload: dict[str, Any] = {"type": "command", "id": "gs-" + uuid.uuid4().hex[:12], "name": name}
            if name == "set_mode":
                if request.mode is None or request.mode.upper() not in MODE_NAMES.values():
                    raise ValueError("Tryb musi być BENCH / AUTONOMOUS / SAFE")
                payload["mode"] = request.mode.upper()
            elif name in {"set_blackout", "set_auto_photo", "arm_camera"}:
                if not isinstance(request.value, (int, bool)) or request.value not in (0, 1):
                    raise ValueError("Wymagana wartość 0 lub 1")
                payload["value"] = int(request.value)
            elif name == "set_battery_mv":
                if type(request.value) is not int or not 2500 <= request.value <= 4500:
                    raise ValueError("Wartość symulowana: 2500–4500 mV")
                payload["value"] = request.value
            elif name == "get_photo":
                if type(request.value) is not int or not 1 <= request.value <= 65535:
                    raise ValueError("ID zdjęcia: 1–65535 (limit ESP32 v1)")
                payload["value"] = request.value
            if self.mode == "demo":
                state.log("tx", json.dumps(payload, ensure_ascii=False))
                self._command_demo(payload)
            else:
                if self.device is None:
                    raise ValueError("Port USB został zamknięty")
                try:
                    self.device.write((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
                except Exception as exc:
                    raise ValueError(f"Nie udało się wysłać komendy: {exc}") from exc
                state.log("tx", f"{name} · id={payload['id']} · wysłano przez USB (bez potwierdzenia)")
            return str(payload["id"])

    def _command_demo(self, payload: dict[str, Any]) -> None:
        name = str(payload["name"])
        status = "ok"
        message = "SIMULATED"
        with state.lock:
            if name == "set_mode":
                mode = next(n for n, s in MODE_NAMES.items() if s == payload["mode"])
                state.mission.update(mode=mode, mode_name=payload["mode"])
                uptime = finite_float(state.heartbeat.get("uptime_s"))
                state.mission["mode_since_uptime_s"] = uptime
                state.mission["orbit_anchor_uptime_s"] = uptime if mode == 2 else None
                state.mission["orbit_number_known"] = mode == 2 and uptime is not None
            elif name == "set_blackout":
                self.demo_blackout = bool(payload["value"])
                state.mission["contact"] = not self.demo_blackout
            elif name == "set_battery_mv":
                state.mission["battery_sim_mv"] = payload["value"]
            elif name == "arm_camera":
                state.relay["armed"] = bool(payload["value"])
                if not payload["value"]:
                    state.relay["on"] = False
            elif name in {"take_photo", "get_photo"}:
                status, message = "error", "DEMO: brak rzeczywistej kamery i JPEG"
            elif name == "set_auto_photo":
                status, message = "error", "DEMO: microSD/FatFs nie jest dostępna"
            elif name == "get_status":
                message = "OBC BENCH (DEMO)"
            elif name == "ping":
                message = "PONG (DEMO)"
            elif name == "dump_logs":
                message = "DEMO: brak rekordów EEPROM"
        state.ingest({"type": "response", "id": payload["id"], "status": status, "message": message,
                      "op": name})


controller = DeviceController()
app = FastAPI(title="SilesiaSat1 Mission Control", version="4.0.0")
app.mount("/assets", StaticFiles(directory=str(FRONTEND)), name="assets")


class ConnectionRequest(BaseModel):
    mode: str
    port: str | None = None


class CommandRequest(BaseModel):
    name: str
    mode: str | None = None
    value: int | bool | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/api/ports")
def available_ports() -> dict[str, Any]:
    if list_ports is None:
        return {"ports": [], "error": "pyserial nie jest zainstalowany"}
    ports = [{"device": p.device, "description": p.description or "Urządzenie szeregowe"}
             for p in list_ports.comports() if p.device.startswith(("/dev/cu.", "COM"))]
    return {"ports": sorted(ports, key=lambda x: x["device"]), "error": None}


@app.get("/api/snapshot")
def snapshot() -> dict[str, Any]:
    return state.snapshot()


@app.post("/api/connect")
def connect(request: ConnectionRequest) -> dict[str, Any]:
    try:
        if request.mode == "demo":
            controller.connect_demo()
        elif request.mode == "serial":
            controller.connect_serial(request.port or "")
        else:
            raise ValueError("Nieznany tryb")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "link": state.snapshot()["link"]}


@app.post("/api/disconnect")
def disconnect() -> dict[str, bool]:
    controller.disconnect()
    return {"ok": True}


@app.post("/api/command")
def command(request: CommandRequest) -> dict[str, Any]:
    try:
        command_id = controller.command(request)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "id": command_id, "status": "sent_not_confirmed"}


@app.get("/api/export.csv")
def export_csv() -> FileResponse:
    with state.lock:
        path = state.session_file
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="Brak sesji")
    return FileResponse(path, filename=path.name, media_type="text/csv")


@app.get("/api/eeprom.csv")
def export_eeprom() -> Response:
    with state.lock:
        records = list(state.eeprom)
    f = io.StringIO()
    w = csv.writer(f)
    keys = ["time", "slot", "valid", "event", "seq", "boot_count", "uptime_ms", "payload_hex"]
    w.writerow(keys)
    for r in records:
        w.writerow([r.get(key, "") for key in keys])
    return Response(f.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="silesiasat_eeprom.csv"'})


@app.get("/api/photos")
def photo_gallery() -> dict[str, Any]:
    items = []
    pattern = re.compile(r"photo_(\d+)_(\d{8})_(\d{6})_(\d{6})\.jpg")
    try:
        paths = sorted(PHOTOS.glob("photo_*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        paths = []
    last_stats = state.photo.last_stats
    for path in paths[:100]:
        match = pattern.fullmatch(path.name)
        if not match:
            continue
        stat = path.stat()
        item: dict[str, Any] = {
            "filename": path.name, "photo_id": int(match.group(1)), "size": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
            "url": "/api/photos/" + path.name,
        }
        metadata_path = PHOTOS / (path.name + ".json")
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            if isinstance(metadata, dict):
                item.update({key: metadata.get(key) for key in ("transfer_s", "rate_bps")})
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        if last_stats and last_stats.get("filename") == path.name:
            item.update({"transfer_s": last_stats.get("transfer_s"), "rate_bps": last_stats.get("rate_bps")})
        items.append(item)
    return {"photos": items}


@app.get("/api/photos/{filename}")
def download_photo(filename: str) -> FileResponse:
    if not re.fullmatch(r"photo_\d+_\d{8}_\d{6}_\d{6}\.jpg", filename):
        raise HTTPException(status_code=404, detail="Nieznane zdjęcie")
    path = PHOTOS / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Plik nie istnieje")
    return FileResponse(path, media_type="image/jpeg", filename=filename, content_disposition_type="inline")


@app.websocket("/ws")
async def websocket_telemetry(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(state.snapshot())
            await asyncio.sleep(.6)
    except Exception:
        return
