#!/usr/bin/env python3
"""
Гибкий сервер для Deye SUN-12K-SG02LP1-EU-AM3 инвертора.
Read-only production API, интегрированный с Data Layer (этап 10).

Только Function Code 03 (Read Holding Registers). Никаких функций записи
(05/06/15/16) — в этом сервере их нет. Регистры, нормализация и хранение
отвечают компонентам Data Layer (domain.register_metadata, domain.normalizer,
storage.sqlite_repository).
"""

import asyncio
import logging
import json
import os
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusIOException
from pathlib import Path

from fastapi import (
    FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Query, Depends,
)
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from pydantic import BaseModel

# Data Layer (этапы 7–8)
from domain.register_metadata import (
    ACTIVE_POLL_REGISTERS,
    REGISTER_MAP,
    RegisterMetadata,
    RegisterStatus,
)
from domain.normalizer import (
    normalize_register,
    normalize_to_reading,
    make_measurement,
    NormalizationResult,
)
from domain.models import (
    MeasurementQuality,
    ConfidenceLevel,
    DataSource,
    Measurement,
    NormalizedReading,
)
from storage.sqlite_repository import SQLiteMeasurementRepository
from domain.telemetry import TelemetrySnapshot, TelemetryValue, utc_now_iso
from services.telemetry_hub import PublishedTelemetry, hub
from api_auth import (
    require_api_key, issue_ws_ticket, consume_ws_ticket, auth_status,
    parse_cors_origins, cors_config, CORS_ORIGINS_ENV,
    WS_TICKET_PREFIX,
)
from control_capability import CONTROL_SERVICE, CONTROL_ALLOWLIST

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class PhysicalModbusDisabled(RuntimeError):
    """Физический Modbus запрещён конфигурацией источника."""

# Инвертор
INVERTER_ID = "deye_sg02lp1_am3"

# Конфигурация (упрощённый — только read-only, нет write-параметров)
CONFIG = {
    "modbus": {
        "host": "192.168.25.15",  # Deye inverter (Modbus TCP через Ebyte NA111-E)
        "port": 502,
        "timeout": 2,
        "slave_id": 1
    },
    "server": {
        "host": "0.0.0.0",
        "port": 8800
    },
    "storage": {
        "db_path": "storage/measurements.db"
    }
}


class DeyeGateway:
    """Основной шлюз для работы с Deye инвертором (строго read-only).

    Читает регистры из domain.register_metadata.REGISTER_MAP (9 регистров этапа 7),
    нормализует через domain.normalizer и сохраняет через storage.repository.
    """

    def __init__(
        self,
        config: Dict,
        repository: Optional[SQLiteMeasurementRepository] = None,
        telemetry_source=None,  # Optional[TelemetrySource] — этап 16
        physical_modbus_allowed: bool = True,
    ) -> None:
        self.config = config
        self.register_map = REGISTER_MAP  # из Data Layer, не инлайновый
        self.client = None
        self.last_data: Dict[str, Any] = {}
        self.connection_status = False
        self.repository = repository
        # Единый источник телеметрии (этап 16). Если задан, read_all_registers()
        # и get_system_status() используют его вместо прямого Modbus-клиента.
        self.telemetry_source = telemetry_source
        # Stage 35A: DEMO/mock никогда не создают физический транспорт.
        self.physical_modbus_allowed = physical_modbus_allowed
        self._last_snapshot = None
        self.source: DataSource = (
            telemetry_source.source if telemetry_source is not None
            else DataSource.MODBUS_REGISTER
        )
        self._offline_task = None
        if telemetry_source is not None:
            # Единственное чтение при подключении источника; выполняет сам
            # источник/poller, а не REST/WS. Дальше consumers читают hub.
            self.refresh_snapshot()

    # ------------------------------------------------------------------
    # Stage 61 — единый Telemetry Snapshot (единственный владелец: poller)
    # ------------------------------------------------------------------

    def refresh_snapshot(self) -> Optional[PublishedTelemetry]:
        """Один цикл чтения источника и атомарная публикация в hub.

        Вызывается ТОЛЬКО при подключении/offline-обновлении, никогда из
        REST/WS-хендлеров для физического poller'а.
        """
        source = self.telemetry_source
        if source is None:
            return None
        try:
            snapshot = source.read()
        except Exception as exc:
            logger.warning("telemetry source read failed: %s", exc)
            snapshot = TelemetrySnapshot(
                inverter_id=INVERTER_ID,
                source=self.source,
                timestamp=utc_now_iso(),
                connection_ok=False,
                values={},
                error=f"source read error: {type(exc).__name__}",
                stale=self._last_snapshot is not None,
            )
        published = self.publish_snapshot(snapshot)
        # DEMO/mock не пишут в Data Layer сами — сохраняем здесь с меткой источника.
        if (
            self.repository is not None
            and snapshot.present_values()
            and not getattr(source, "persists_itself", False)
        ):
            try:
                rows = [
                    Measurement(
                        inverter_id=snapshot.inverter_id,
                        register_address=value.register_address,
                        parameter_name=name,
                        raw_value=value.raw_value,
                        normalized_value=value.normalized_value,
                        unit=value.unit,
                        timestamp=datetime.fromisoformat(value.timestamp),
                        quality=MeasurementQuality(value.quality),
                        confidence=ConfidenceLevel(value.confidence),
                        source=self.source,
                        description=f"{self.source.value} telemetry (stage 16)",
                    )
                    for name, value in snapshot.present_values().items()
                ]
                self.repository.save_measurements_batch(rows)
            except Exception as exc:
                logger.warning(f"Failed to persist telemetry snapshot: {exc}")
        return published

    def publish_snapshot(
        self,
        snapshot: TelemetrySnapshot,
        status: Optional[Dict[str, Any]] = None,
    ) -> PublishedTelemetry:
        """Публикует готовый snapshot; данные не перемаркируются."""
        self._last_snapshot = snapshot
        self.last_data = snapshot.to_read_all_dict()
        self.connection_status = snapshot.connection_ok
        published = hub.publish(snapshot, status or self._system_status())
        return published

    def ensure_snapshot(self) -> Optional[PublishedTelemetry]:
        """REST/WS читают уже опубликованный snapshot.

        Для DEMO/mock (не владельцев Modbus) допускается ленивое обновление
        одного снимка: оно не выполняет FC03 и не создаёт poller.
        """
        published = hub.current()
        if published is not None and published.source == self.source.value:
            return published
        source = self.telemetry_source
        if source is not None and not getattr(source, "persists_itself", False):
            return self.refresh_snapshot()
        return published

    async def start_offline_publisher(self, interval: float = 5.0) -> None:
        """Периодически обновляет только DEMO/mock; физический Modbus не трогает."""
        source = self.telemetry_source
        if source is None or getattr(source, "persists_itself", False):
            return
        if self._offline_task is not None and not self._offline_task.done():
            return

        async def loop() -> None:
            while True:
                await asyncio.sleep(interval)
                self.refresh_snapshot()

        self._offline_task = asyncio.create_task(loop(), name="offline-telemetry-publisher")

    async def stop_offline_publisher(self) -> None:
        task = self._offline_task
        self._offline_task = None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    async def connect(self) -> bool:
        """Подключение к инвертору (Modbus TCP client, read-only)."""
        if not self.physical_modbus_allowed:
            logger.info("Physical Modbus disabled by source configuration")
            self.connection_status = False
            return False
        try:
            self.client = ModbusTcpClient(
                host=self.config["modbus"]["host"],
                port=self.config["modbus"]["port"],
                timeout=self.config["modbus"]["timeout"],
            )
            connected = self.client.connect()
            if connected:
                self.connection_status = True
                logger.info("Connected to Deye inverter")
                return True
            else:
                self.connection_status = False
                logger.error("Failed to connect to Deye inverter")
                return False
        except Exception as e:
            self.connection_status = False
            logger.error(f"Connection error: {e}")
            return False

    async def disconnect(self) -> None:
        """Отключение от инвертора."""
        if self.client:
            self.client.close()
            self.connection_status = False
            logger.info("Disconnected from Deye inverter")

    # ------------------------------------------------------------------
    # Read-only register access
    # ------------------------------------------------------------------

    async def read_register(self, address: int) -> Optional[NormalizationResult]:
        """Чтение одного регистра с нормализацией через Data Layer.

        Возвращает NormalizationResult (raw + decoded + normalized + confidence).
        При успешном чтении и наличии репозитория — сохраняет измерение в SQLite.
        """

        if not self.connection_status:
            ok = await self.connect()
            if not ok:
                return None

        metadata: Optional[RegisterMetadata] = self.register_map.get(address)
        if not metadata:
            logger.error(f"Unknown register address: {address}")
            return None

        try:
            device_id = self.config["modbus"].get("slave_id", 1)
            result = self.client.read_holding_registers(
                address, count=1, device_id=device_id
            )
            if result.isError():
                logger.error(f"Failed to read register {address}")
                return None

            raw_value = result.registers[0]
            # Для S_WORD — дополнительно декодируем знаковое (two's complement),
            # но normalize_register тоже сделает это. Передаём raw как есть,
            # normalize_register расправится со signedness по metadata.is_signed.
            norm_result = normalize_register(address, raw_value, metadata)

            # Сохраняем в репозиторий (если нормализация успешна)
            if self.repository and norm_result.ok:
                measurement = make_measurement(
                    inverter_id=INVERTER_ID,
                    register_address=norm_result.register_address,
                    parameter_name=norm_result.parameter_name,
                    raw_value=norm_result.raw_value,
                    normalized_value=norm_result.normalized_value,
                    unit=norm_result.unit,
                    timestamp=datetime.now(timezone.utc),
                    quality=norm_result.quality,
                    confidence=norm_result.confidence,
                    source=self.source,
                    description=metadata.description,
                )
                try:
                    self.repository.save_measurement(measurement)
                except Exception as exc:
                    logger.warning(f"Failed to persist measurement {address}: {exc}")

            return norm_result

        except ModbusIOException as e:
            logger.error(f"Modbus I/O error reading register {address}: {e}")
            self.connection_status = False
            return None
        except Exception as e:
            logger.error(f"Error reading register {address}: {e}")
            self.connection_status = False
            return None

    async def read_all_registers(self) -> Dict[str, Any]:
        """Чтение всех регистров этапа 7 (FC 03, count=1, последовательно).

        Возвращает словарь: имя параметра → нормализованные данные.
        При недоступности Modbus — пустой словарь (быстрый выход).
        """

        data: Dict[str, Any] = {}
        if self.telemetry_source is not None:
            # Stage 61: REST/WS никогда не запускают цикл чтения. Возвращаем
            # уже опубликованный snapshot (offline-источник обновляется лениво
            # один раз через ensure_snapshot, без FC03).
            published = self.ensure_snapshot()
            if published is not None:
                return published.snapshot.to_read_all_dict()
            return data

        if not self.physical_modbus_allowed:
            # DEMO/mock: физический транспорт не создаётся и не открывается.
            self.connection_status = False
            return data
        if not self.connection_status:
            ok = await self.connect()
            if not ok:
                return data

        for address in sorted(self.register_map.keys()):
            if not self.connection_status:
                break
            norm_result = await self.read_register(address)
            if norm_result and norm_result.ok:
                metadata = self.register_map[address]
                data[metadata.name] = {
                    "raw_value": norm_result.raw_value,
                    "normalized_value": norm_result.normalized_value,
                    "unit": norm_result.unit,
                    "formula": norm_result.formula,
                    "confidence": norm_result.confidence.value,
                    "quality": norm_result.quality.value,
                    "address": address,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

        self.last_data = data
        return data

    def _system_status(self) -> Dict[str, Any]:
        """Синхронное построение статуса (используется и publish, и REST)."""
        published = hub.current()
        if published is not None and published.source != self.source.value:
            published = None
        snapshot = published.snapshot if published is not None else self._last_snapshot
        last_update = snapshot.timestamp if snapshot is not None else datetime.now(timezone.utc).isoformat()
        inverter_id = snapshot.inverter_id if snapshot is not None else INVERTER_ID
        if snapshot is not None:
            connection_status = snapshot.connection_ok
        elif self.telemetry_source is not None:
            connection_status = self.telemetry_source.connection_ok
        else:
            connection_status = self.connection_status
        # Stage 35A:известные метаданные / активный polling / физическое подтверждение — разные понятия.
        active_map = getattr(self.telemetry_source, "_active", None)
        if self.source in (DataSource.DEMO_SIMULATOR, DataSource.MOCK):
            active_addresses: list[int] = []
        elif active_map is not None:
            active_addresses = sorted(active_map.keys())
        elif self.physical_modbus_allowed:
            active_addresses = sorted(ACTIVE_POLL_REGISTERS.keys())
        else:
            active_addresses = []
        confirmed_count = sum(
            1 for m in self.register_map.values()
            if m.physical_status == RegisterStatus.PHYSICALLY_CONFIRMED.value
        )
        status: Dict[str, Any] = {
            "connection_status": connection_status,
            "last_update": last_update,
            "inverter_id": inverter_id,
            # Legacy-поля: количество известных метаданных (обратная совместимость).
            "available_registers": len(self.register_map),
            "registers": sorted(self.register_map.keys()),
            "source": self.source.value,
            # Новые однозначные поля Stage 35A.
            "known_registers_count": len(self.register_map),
            "active_registers_count": len(active_addresses),
            "active_register_addresses": active_addresses,
            "physically_confirmed_registers_count": confirmed_count,
        }
        if published is not None:
            status.update({
                "stale": published.stale,
                "sequence": published.sequence,
                "published_at": published.published_at,
                "last_success": published.status.get("last_success"),
                "last_error": published.status.get("last_error"),
                "error_count": published.status.get("error_count"),
                "missed_cycles": published.status.get("missed_cycles"),
                "last_cycle_ms": published.status.get("last_cycle_ms"),
                "cycles": published.status.get("cycles"),
                "failed_cycles": published.status.get("failed_cycles"),
                "success_count": published.status.get("success_count"),
                "polling_state": published.status.get("state"),
                "polling_running": published.status.get("polling_running"),
                "extended_polling": published.status.get("extended_polling"),
            })
        elif snapshot is not None:
            status["stale"] = snapshot.stale
            if snapshot.error:
                status["last_error"] = snapshot.error
        return status

    async def get_system_status(self) -> Dict[str, Any]:
        """Async-совместимая обёртка для существующих REST-потребителей."""
        return self._system_status()


# ------------------------------------------------------------------
# Stage 86: same-origin Web UI at /app (static bundle from web/dist)
# ------------------------------------------------------------------

WEB_APP_PREFIX = "/app"
WEB_DIST_ENV = "SUNLINK_WEB_DIST"
_DEFAULT_WEB_DIST = Path(__file__).resolve().parent / "web" / "dist"
_WEB_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
    ".map": "application/json",
}


def web_dist_dir() -> Path:
    """Directory with the built Web UI; SUNLINK_WEB_DIST overrides the default."""
    configured = os.getenv(WEB_DIST_ENV, "").strip()
    return Path(configured) if configured else _DEFAULT_WEB_DIST


def resolve_web_asset(dist: Path, relative: str) -> Optional[Path]:
    """Map a URL path under /app/ to a file inside dist, or None.

    Rejects traversal, absolute paths, hidden files and anything that is not a
    regular file with a known static extension. Never raises.
    """
    if not relative or relative.startswith("/") or "\\" in relative or "\x00" in relative:
        return None
    parts = [p for p in relative.split("/") if p]
    if not parts or any(p in (".", "..") or p.startswith(".") for p in parts):
        return None
    candidate = dist.joinpath(*parts)
    try:
        resolved = candidate.resolve(strict=True)
        dist_resolved = dist.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if dist_resolved not in resolved.parents:
        return None
    if not resolved.is_file():
        return None
    if resolved.suffix.lower() not in _WEB_STATIC_TYPES:
        return None
    return resolved


def _web_file_response(path: Path) -> FileResponse:
    return FileResponse(
        path,
        media_type=_WEB_STATIC_TYPES[path.suffix.lower()],
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


# ------------------------------------------------------------------
# FastAPI приложение
# ------------------------------------------------------------------

app = FastAPI(title="Deye Gateway API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    # Stage 84: explicit allowlist from SUNLINK_CORS_ORIGINS; never "*" with credentials.
    allow_origins=parse_cors_origins(os.getenv(CORS_ORIGINS_ENV)),
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["X-API-Key", "Content-Type", "Authorization"],
)

# Глобальные переменные
_repository = SQLiteMeasurementRepository(CONFIG["storage"]["db_path"])
gateway = DeyeGateway(CONFIG, repository=_repository)
# Stage 61: список заменён подписками TelemetryHub; каждый клиент получает
# один и тот же опубликованный snapshot, а не собственный цикл опроса.


class ReadRequest(BaseModel):
    addresses: Optional[List[int]] = None


# ------------------------------------------------------------------
# Endpoints (совместимость с Android — сохранены)
# ------------------------------------------------------------------

@app.get("/")
async def root():
    """Базовый endpoint."""
    return {"message": "Deye Gateway API", "version": "2.0.0", "read_only": True}


@app.get("/app", include_in_schema=False)
async def web_app_redirect():
    """`/app` -> `/app/` so relative asset URLs (./styles.css) resolve under /app/."""
    return RedirectResponse(url=f"{WEB_APP_PREFIX}/", status_code=308)


@app.get("/app/", include_in_schema=False)
async def web_app_index():
    index = web_dist_dir() / "index.html"
    if not index.is_file():
        return JSONResponse(
            status_code=503,
            content={"detail": "Web UI is not installed on this backend", "path": WEB_APP_PREFIX + "/"},
        )
    return _web_file_response(index)


@app.get("/app/{asset_path:path}", include_in_schema=False)
async def web_app_asset(asset_path: str):
    asset = resolve_web_asset(web_dist_dir(), asset_path)
    if asset is None:
        # SPA fallback only for extension-less paths; never serve HTML for a missing asset.
        if "." not in asset_path.rsplit("/", 1)[-1]:
            index = web_dist_dir() / "index.html"
            if index.is_file():
                return _web_file_response(index)
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return _web_file_response(asset)


@app.get("/status", dependencies=[Depends(require_api_key)])
async def get_status():
    """Получение статуса системы."""
    return await gateway.get_system_status()


@app.get("/api/inverters", dependencies=[Depends(require_api_key)])
async def get_inverters():
    """Список инверторов, которые обслуживает этот gateway.

    Gateway — одноканальный: он читает один сконфигурированный инвертор.
    Возвращаем реальный inverter_id и статус, без выдуманных устройств.
    """
    status = await gateway.get_system_status()
    return {
        "inverters": [
            {
                "inverter_id": status["inverter_id"],
                "online": status["connection_status"],
                "available_registers": status["available_registers"],
                "source": status["source"],
            }
        ],
        "count": 1,
        "source": status["source"],
    }


@app.get("/registers", dependencies=[Depends(require_api_key)])
async def get_registers():
    """Получение списка регистров (из Data Layer register_metadata)."""
    return {
        "registers": [
            {
                "address": addr,
                "name": reg.name,
                "data_type": reg.data_type,
                "scale": reg.scale,
                "unit": reg.unit,
                "confidence": reg.confidence.value,
                "provisional_reason": reg.provisional_reason,
                "description": reg.description,
            }
            for addr, reg in gateway.register_map.items()
        ],
        "count": len(gateway.register_map),
        "source": "domain.register_metadata (stage 7)",
    }


@app.post("/read")
async def read_registers(request: ReadRequest):
    """Прямое чтение отключено: оно создавало бы второй Modbus master.

    Разовые чтения выполняются только через существующий poller и его очередь.
    Текущие значения доступны через /api/telemetry/full и /api/live/raw.
    """
    raise HTTPException(
        status_code=403,
        detail="Direct register read is disabled: use the single existing poller telemetry endpoints",
    )


# Удалён: POST /write, POST /emergency-stop, POST /emergency-resume
# (запись Modbus запрещена — строго read-only)


def _flat_live(data: Dict[str, Any], status: Dict[str, Any]) -> Dict[str, Any]:
    """Плоский JSON для Android (сумісність з SvitGrid-style полями).

    Берет normalized_value из нормализованных данных Data Layer.

    ВАЖНО (этап 12): отсутствующий регистр НЕ подменяется нулём. Если
    register_map не содержит параметра (например, p_grid/p_load), поле
    возвращается как null — Android отображает «—». Ранее здесь были
    заглушки 0.0 и p_load = battery_power, что меняло смысл показателя.
    """

    def v(name: str) -> Optional[float]:
        """Нормализованное значение или None, если регистра нет."""
        item = data.get(name)
        if isinstance(item, dict):
            value = item.get("normalized_value")
            return float(value) if value is not None else None
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            return float(item)
        return None

    p_string1 = v("pv1_power")
    p_string2 = v("pv2_power")
    p_string3 = v("pv3_power")
    pv_values = [p for p in (p_string1, p_string2, p_string3) if p is not None]
    # Сохраняем legacy-семантику частичной суммы, чтобы не ломать старых клиентов.
    # Полная сумма доступна отдельно как pv_total_power с confidence=calculated.
    p_sun = float(sum(pv_values)) if pv_values else None
    # Stage 63: legacy-псевдонимы получают РЕАЛЬНОЕ значение того же измерения,
    # если оно есть в snapshot. Отсутствие остаётся null, не 0.
    p_grid = v("grid_power")
    p_load = v("load_power")

    flat = {
        "p_sun": p_sun,
        "p_load": p_load,
        "p_batt": v("battery_power"),
        "p_grid": p_grid,
        "batt_soc": v("battery_soc"),
        "battery_voltage": v("battery_voltage"),
        "battery_current": v("battery_current"),
        "dc_temperature": v("dc_temperature"),
        "ac_temperature": v("ac_temperature"),
        "pv1_power": p_string1,
        "pv2_power": p_string2,
        "pv3_power": p_string3,
        "p_string1": p_string1,
        "p_string2": p_string2,
        "p_string3": p_string3,
        # Этап 24: явная маркировка PROVISIONAL-параметров для Android UI.
        "provisional_parameters": sorted(
            name for name, item in data.items()
            if isinstance(item, dict) and item.get("confidence") == "provisional"
        ),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "connection_status": status.get("connection_status", False),
        "inverter_id": status.get("inverter_id", INVERTER_ID),
        "available_registers": status.get("available_registers", len(REGISTER_MAP)),
        # Источник данных: Android должен явно помечать DEMO.
        "source": status.get("source", DataSource.MODBUS_REGISTER.value),
    }
    # Добавляем все нормализованные значения плоско
    for name, item in data.items():
        if name not in flat and isinstance(item, dict) and item.get("normalized_value") is not None:
            flat[name] = item["normalized_value"]
    return flat


@app.get("/live", dependencies=[Depends(require_api_key)])
async def get_live_data():
    """Получение live данных (с fallback, если Modbus недоступен)."""
    try:
        published = gateway.ensure_snapshot()
        data = published.snapshot.to_read_all_dict() if published else {}
        status = await gateway.get_system_status()
        flat = _flat_live(data, status)
        if not data:
            flat["error"] = (published.snapshot.error if published else None) or "No published telemetry"
        return {
            "data": data,
            "status": status,
            "p_sun": flat["p_sun"],
            "p_load": flat["p_load"],
            "p_batt": flat["p_batt"],
            "p_grid": flat["p_grid"],
            "inverter_id": flat["inverter_id"],
            "source": flat["source"],
            "timestamp": (published.snapshot.timestamp if published else flat["timestamp"]),
        }
    except Exception as exc:
        # Нет данных — честно null + error, никаких выдуманных нулей.
        return {
            "data": {},
            "status": {"connection_status": False, "source": gateway.source.value},
            "p_sun": None,
            "p_load": None,
            "p_batt": None,
            "p_grid": None,
            "inverter_id": INVERTER_ID,
            "source": gateway.source.value,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "error": f"Modbus unavailable: {exc}",
        }


@app.get("/api/live/raw", dependencies=[Depends(require_api_key)])
async def get_live_raw():
    """Плоский JSON для Android (сумісність з SvitGrid-style полями)."""
    try:
        published = gateway.ensure_snapshot()
        data = published.snapshot.to_read_all_dict() if published else {}
        status = await gateway.get_system_status()
        flat = _flat_live(data, status)
        if published is not None:
            #timestamp снимка, а не время HTTP-запроса: старые данные не молодеют.
            flat["timestamp"] = published.snapshot.timestamp
            flat["stale"] = published.stale
            flat["sequence"] = published.sequence
        if not data:
            flat["error"] = (published.snapshot.error if published else None) or "No published telemetry"
        return flat
    except Exception as e:
        return {"error": str(e), "timestamp": datetime.now(timezone.utc).isoformat(), "connection_status": False}


# ------------------------------------------------------------------
# Unified telemetry & statistics (comprehensive development stage)
# ------------------------------------------------------------------

@app.get("/api/telemetry/full", dependencies=[Depends(require_api_key)])
async def get_full_telemetry():
    """Категориальная модель телеметрии. Отсутствующие поля остаются null."""
    try:
        published = gateway.ensure_snapshot()
        if published is not None:
            full = published.snapshot.to_full_dict()
            full["sequence"] = published.sequence
            return full
        # Пока poller не опубликовал первый снимок — честно пустой snapshot.
        return TelemetrySnapshot(
            inverter_id=INVERTER_ID,
            source=gateway.source,
            timestamp=utc_now_iso(),
            connection_ok=gateway.connection_status,
            values={},
            stale=True,
        ).to_full_dict()
    except Exception as exc:
        logger.error(f"Failed to build full telemetry: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/telemetry/quality", dependencies=[Depends(require_api_key)])
async def get_telemetry_quality():
    """Доступность и качество параметров; ошибки не маскируются нулями."""
    try:
        published = gateway.ensure_snapshot()
        snapshot = published.snapshot if published is not None else None
        full = snapshot.to_full_dict() if snapshot is not None else {
            "source": gateway.source.value,
            "timestamp": utc_now_iso(),
            "stale": True,
            "categories": {},
        }
        total = 0
        available = 0
        by_confidence: Dict[str, int] = {}
        categories: Dict[str, Dict[str, int]] = {}
        for name, fields in full["categories"].items():
            cat_total = 0
            cat_available = 0
            for item in fields.values():
                if item is None:
                    continue
                cat_total += 1
                total += 1
                if item.get("normalized_value") is not None:
                    cat_available += 1
                    available += 1
                confidence = item.get("confidence", "unknown")
                by_confidence[str(confidence)] = by_confidence.get(str(confidence), 0) + 1
            categories[name] = {"total": cat_total, "available": cat_available}
        return {
            "source": full["source"],
            "timestamp": full["timestamp"],
            "stale": full["stale"],
            "known_parameters": total,
            "available_parameters": available,
            "unavailable_parameters": total - available,
            "by_confidence": by_confidence,
            "categories": categories,
            "active_registers": (
                list(published.status["active_registers"])
                if published is not None and "active_registers" in published.status
                else sorted(ACTIVE_POLL_REGISTERS.keys())
            ),
            "extended_polling": (
                published.status.get("extended_polling", {"enabled": False})
                if published is not None else {"enabled": False}
            ),
            "connection_status": full.get("connection_status", False),
            "last_success": published.status.get("last_success") if published else None,
            "last_error": published.status.get("last_error") if published else None,
            "missed_cycles": published.status.get("missed_cycles") if published else None,
            "last_cycle_ms": published.status.get("last_cycle_ms") if published else None,
            "cycles": published.status.get("cycles") if published else None,
            "failed_cycles": published.status.get("failed_cycles") if published else None,
            "error_count": published.status.get("error_count") if published else None,
            "polling_state": published.status.get("state") if published else None,
            "sequence": published.sequence if published else 0,
        }
    except Exception as exc:
        logger.error(f"Failed to build telemetry quality: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/stats/summary", dependencies=[Depends(require_api_key)])
async def get_stats_summary(
    parameter: str = Query(..., description="Parameter name"),
    start: str = Query(..., description="ISO-8601 UTC start"),
    end: str = Query(..., description="ISO-8601 UTC end"),
):
    """Минимум/максимум/среднее/сумма за период из истории измерений."""
    try:
        start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))
        return _repository.get_statistics(INVERTER_ID, parameter, start_dt, end_dt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid timestamp: {exc}")
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    except Exception as exc:
        logger.error(f"Failed to aggregate statistics: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/telemetry/catalog", dependencies=[Depends(require_api_key)])
async def get_telemetry_catalog():
    """Каталог известных параметров (описания, без фактических значений)."""
    try:
        from services.telemetry_catalog import build_catalog
        return build_catalog()
    except Exception as exc:
        logger.error(f"Failed to build telemetry catalog: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/health")
async def get_health():
    return {
        "status": "ok",
        "read_only": True,
        "source": gateway.source.value,
        "connection_status": gateway.connection_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **auth_status(),  # non-secret: auth_enabled, env name, ticket TTL
        **cors_config(),  # non-secret: allowlist size, env name
    }


@app.post("/api/auth/ws-ticket", dependencies=[Depends(require_api_key)])
async def create_ws_ticket():
    """Short-lived single-use ticket for WebSocket subprotocol auth."""
    return issue_ws_ticket()


@app.get("/api/version")
async def get_version():
    return {"api": "2.1.0", "gateway": "2.0.0", "protocol": "read-only FC03"}


# ------------------------------------------------------------------
# Production endpoints (этап 10) — Data Layer measurements
# ------------------------------------------------------------------

@app.get("/api/measurements/latest", dependencies=[Depends(require_api_key)])
async def get_latest_measurements():
    """Все последние измерения инвертора (по одному на параметр)."""
    try:
        measurements = _repository.get_all_latest(INVERTER_ID)
        return {
            "inverter_id": INVERTER_ID,
            "count": len(measurements),
            "measurements": [m.to_dict() for m in measurements],
        }
    except Exception as e:
        logger.error(f"Failed to get latest measurements: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/measurements/latest/{parameter}", dependencies=[Depends(require_api_key)])
async def get_latest_measurement(parameter: str):
    """Последнее измерение конкретного параметра."""
    try:
        m = _repository.get_latest(INVERTER_ID, parameter)
        if m is None:
            raise HTTPException(status_code=404, detail=f"Parameter '{parameter}' not found")
        return m.to_dict()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get latest measurement {parameter}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/measurements/history", dependencies=[Depends(require_api_key)])
async def get_measurement_history(
    parameter: str = Query(..., description="Имя параметра"),
    start: str = Query(..., description="Начало периода (ISO-8601 UTC)"),
    end: str = Query(..., description="Конец периода (ISO-8601 UTC)"),
):
    """История измерений параметра за период."""
    try:
        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid date format: {e}")

    try:
        measurements = _repository.get_history(INVERTER_ID, parameter, start_dt, end_dt)
        return {
            "inverter_id": INVERTER_ID,
            "parameter": parameter,
            "start": start,
            "end": end,
            "count": len(measurements),
            "measurements": [m.to_dict() for m in measurements],
        }
    except Exception as e:
        logger.error(f"Failed to get history for {parameter}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/history/series", dependencies=[Depends(require_api_key)])
async def get_history_series(
    parameter: str = Query(..., description="Parameter name"),
    period: str = Query(..., description="24h | 7d | 30d"),
    end: Optional[str] = Query(None, description="ISO-8601 UTC end, default now"),
):
    """Временной ряд с агрегацией и явными пропусками (null points)."""
    try:
        from services.history_service import build_series
        return build_series(_repository, INVERTER_ID, parameter, period, end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error(f"Failed to build history series: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# ------------------------------------------------------------------
# Weather (без изменений — для прогноза на экране Android)
# ------------------------------------------------------------------

import httpx  # noqa: E402

WMO_ICONS = {
    0: "☀️", 1: "🌤", 2: "⛅", 3: "☁️",
    45: "🌫", 48: "🌫", 51: "🌦", 53: "🌦",
    55: "🌦", 61: "🌧", 63: "🌧", 65: "🌧",
    71: "🌨", 73: "🌨", 75: "🌨", 77: "🌨",
    80: "🌦", 81: "🌧", 82: "🌧", 85: "🌨",
    86: "🌨", 95: "⛈", 96: "⛈", 99: "⛈"
}

WMO_DESC = {
    0: "Ясно", 1: "Переважно ясно", 2: "Частково хмарно",
    3: "Хмарно", 45: "Туман", 48: "Туман з інеєм",
    51: "Легка мряка", 53: "Помірна мряка", 55: "Густа мряка",
    61: "Легкий дощ", 63: "Помірний дощ", 65: "Сильний дощ",
    71: "Легкий сніг", 73: "Помірний сніг", 75: "Сильний сніг",
    77: "Снігові зерна", 80: "Легкі зливи", 81: "Помірні зливи",
    82: "Сильні зливи", 85: "Легкий сніг", 86: "Сильний сніг",
    95: "Гроза", 96: "Гроза з градом", 99: "Сильна гроза"
}


@app.get("/weather", dependencies=[Depends(require_api_key)])
async def get_weather():
    """Поточна погода з Open-Meteo."""
    try:
        lat = 50.35  # Київ
        lon = 30.95

        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,apparent_temperature",
            "timezone": "Europe/Kiev"
        }

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params, timeout=10.0)
            data = response.json()

        current = data.get("current", {})
        code = current.get("weather_code", 0)

        return {
            "temp": current.get("temperature_2m", 0),
            "feels": current.get("apparent_temperature", 0),
            "humidity": current.get("relative_humidity_2m", 0),
            "wind": current.get("wind_speed_10m", 0),
            "code": code,
            "icon": WMO_ICONS.get(code, "❓"),
            "desc": WMO_DESC.get(code, "Невідомо")
        }
    except Exception as e:
        logger.error(f"Помилка отримання погоди: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/forecast", dependencies=[Depends(require_api_key)])
async def get_forecast():
    """Прогноз на 3 дні з Open-Meteo."""
    try:
        lat = 50.35  # Київ
        lon = 30.95

        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "timezone": "Europe/Kiev",
            "forecast_days": 3
        }

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params, timeout=10.0)
            data = response.json()

        daily = data.get("daily", {})
        days = []

        for i in range(len(daily.get("time", []))):
            code = daily.get("weather_code", [])[i] if i < len(daily.get("weather_code", [])) else 0
            days.append({
                "date": daily.get("time", [])[i],
                "temp_max": daily.get("temperature_2m_max", [])[i],
                "temp_min": daily.get("temperature_2m_min", [])[i],
                "precip": daily.get("precipitation_probability_max", [])[i],
                "icon": WMO_ICONS.get(code, "❓"),
                "desc": WMO_DESC.get(code, "Невідомо")
            })

        return {"days": days}
    except Exception as e:
        logger.error(f"Помилка отримання прогнозу: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ------------------------------------------------------------------
# WebSocket для real-time обновлений
# ------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Broadcast уже опубликованных snapshot — без polling на клиента."""
    protocols = websocket.headers.get("sec-websocket-protocol", "")
    if not consume_ws_ticket(protocols):
        await websocket.close(code=1008, reason="unauthorized")
        return
    selected = next(
        (value.strip() for value in protocols.split(",")
         if value.strip().startswith(WS_TICKET_PREFIX)),
        None,
    )
    await websocket.accept(subprotocol=selected)
    await hub.start()  # идемпотентно; одна broadcast-задача на процесс.
    gateway.ensure_snapshot()
    subscription = hub.subscribe()
    if subscription is None:
        await websocket.close(code=1008, reason="too many telemetry subscribers")
        return
    token, queue = subscription

    try:
        while True:
            published = await queue.get()
            if published is None:  # сигнал остановки при shutdown
                break
            message = {
                "type": "live_data",
                "data": published.snapshot.to_read_all_dict(),
                "status": published.ws_status(),
                #timestamp цикла, а не времени отправки: старые данные не молодеют.
                "timestamp": published.snapshot.timestamp,
                "sequence": published.sequence,
            }
            await websocket.send_text(json.dumps(message))
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as exc:
        logger.warning("WebSocket telemetry error: %s", exc)
    finally:
        hub.unsubscribe(token)


@app.on_event("startup")
async def startup_event():
    """Запуск одного broadcaster и (только для demo/mock) offline-publisher."""
    await hub.start()
    await gateway.start_offline_publisher()


@app.on_event("shutdown")
async def shutdown_event():
    """Остановка всех фоновых задач без утечек."""
    logger.info("Shutting down Deye Gateway Server")
    await gateway.stop_offline_publisher()
    await hub.stop()
    source = getattr(gateway, "telemetry_source", None)
    if source is not None and hasattr(source, "stop"):
        source.stop()
    await gateway.disconnect()
    _repository.close()


# Stage 93: read-only control capability API. There is deliberately NO route
# that executes a command (no POST/PUT/DELETE /api/control/*).
@app.get("/api/control/capabilities", dependencies=[Depends(require_api_key)])
async def control_capabilities():
    return {
        "capabilities": CONTROL_SERVICE.capabilities(),
        "confidence_counts": CONTROL_SERVICE.confidence_counts(),
        "allowlist_size": len(CONTROL_ALLOWLIST),
        "writes_enabled": False,
    }


@app.get("/api/control/audit", dependencies=[Depends(require_api_key)])
async def control_audit():
    return {"entries": CONTROL_SERVICE.audit(), "writes_enabled": False}


# Stage 86: registered LAST so real /api/* routes (matched in registration
# order) always win; anything else under /api/ is a JSON 404, never SPA HTML.
@app.api_route("/api/{unknown:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def api_not_found(unknown: str):
    return JSONResponse(status_code=404, content={"detail": "Not Found"})

if __name__ == "__main__":
    # Stage 25B.1: один FastAPI app, два listener (HTTP 8800 + HTTPS 9443).
    # TLS завершается в Uvicorn; Reverse Proxy не используется.
    from tls_config import TlsConfig, TlsConfigError
    from listener_config import run_listeners
    from data_source_config import DataSourceConfig, PHYSICAL_SOURCES
    from services.production_pipeline import build_production_poller, attach_to_gateway
    from services.extended_polling import ExtendedPollingConfig, build_extended_poller

    # Stage 27/33: единый physical pipeline. DEMO/mock не запускаются в production.
    source_cfg = DataSourceConfig.from_env()
    if source_cfg.source in PHYSICAL_SOURCES:
        gateway.physical_modbus_allowed = True
        poller, _, _ = build_production_poller(source_cfg, _repository)
        attach_to_gateway(gateway, poller)
        poller.start()  # Stage 48: фоновый цикл живёт независимо от HTTP-клиентов.
        logger.info(
            "Production pipeline attached: %s, registers=%s",
            source_cfg.source,
            sorted(getattr(poller, "_active", {}).keys()),
        )
        # Stage 42: дополнительные FC03-задания выполняет ТОТ ЖЕ poller.
        extended_cfg = ExtendedPollingConfig.from_env()
        if extended_cfg.enabled:
            build_extended_poller(source_cfg, extended_cfg, existing_poller=poller)
            status = poller.get_status().get("extended_polling", {})
            logger.info(
                "Extended polling attached to existing poller: jobs=%s dry_run=%s",
                status.get("jobs"), status.get("dry_run"),
            )
        # Stage 65: независимые read-only группы. Все флаги по умолчанию выключены;
        # при включении задания идут в ТОТ ЖЕ poller через attach_more_jobs.
        from services.stage65_activation import attach_to_poller, battery_voltage_enabled
        # Stage 75: battery voltage читается вместе с SOC одним FC03 183-184,
        # без пятого задания в очереди. Master flag его не включает.
        poller.set_battery_voltage_enabled(battery_voltage_enabled())
        if attach_to_poller(poller):
            logger.info(
                "Stage 65 groups attached to existing poller: %s",
                [j.address for j in poller._extended_queue.jobs],
            )
    else:
        # Stage 35A: offline source явно подключается, физический Modbus выключен.
        from services.telemetry_sources import DemoTelemetrySource, MockTelemetrySource
        from modbus.mock_fc03_transport import MockFc03Transport

        gateway.physical_modbus_allowed = False
        if source_cfg.source == "mock":
            gateway.telemetry_source = MockTelemetrySource(MockFc03Transport({}))
        else:
            gateway.telemetry_source = DemoTelemetrySource()
        gateway.source = gateway.telemetry_source.source
        logger.info(
            "Offline source attached: %s (physical Modbus disabled)",
            gateway.source.value,
        )

    try:
        cfg = TlsConfig.from_env()
    except TlsConfigError as exc:
        logger.error("Invalid listener configuration: %s", exc)
        raise SystemExit(2) from exc

    asyncio.run(run_listeners(app, cfg))


