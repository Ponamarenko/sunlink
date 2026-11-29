"""
SunLink Stage 61 — единый publish/subscribe канал телеметрии.

Poller остаётся единственным владельцем Modbus.После завершения цикла он
атомарно публикует immutable PublishedTelemetry в TelemetryHub. REST и WebSocket
читают ТОЛЬКО опубликованный snapshot и никогда не инициируют чтение регистров.

Ключевые правила:
  * старые measurements сохраняют свой timestamp — snapshot не перемаркируется;
  * stale вычисляется по времени последнего успешного цикла и интервалу опроса;
  * подписчики получают один и тот же объект snapshot (broadcast, без polling);
  * очереди подписчиков ограничены: медленный клиент не блокирует остальных;
  * все публикации и подписки защищены блокировкой и sequence number.
"""

from __future__ import annotations

import asyncio
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional, Tuple

from domain.telemetry import TelemetrySnapshot, utc_now_iso

# 30 с штатный опрос; 90 с = три пропущенных цикла. Задержка не скрывается.
DEFAULT_STALE_AFTER_SECONDS = 90.0
DEFAULT_MAX_SUBSCRIBERS = 50
DEFAULT_QUEUE_MAXSIZE = 2


def parse_iso_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Безопасный разбор ISO-8601; не разобраное время не объявляется stale."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class PublishedTelemetry:
    """Неизменяемая публикация: один snapshot для всех потребителей."""

    snapshot: TelemetrySnapshot
    sequence: int
    published_at: str
    source: str
    stale: bool
    status: Mapping[str, Any]
    # Stage 63: какие поля реально обновлены в этом цикле, а какие только
    # перенесены из предыдущего снимка. sequence НЕ означает «все поля новые».
    updated_fields: tuple = ()
    stale_fields: tuple = ()

    def ws_status(self) -> Dict[str, Any]:
        """Статус в кадре /ws; сохраняет все прежние ключи и добавляет новые."""
        result = dict(self.status)
        result.update({
            "connection_status": self.snapshot.connection_ok,
            "last_update": self.snapshot.timestamp,
            "inverter_id": self.snapshot.inverter_id,
            "source": self.source,
            "stale": self.stale,
            "updated_fields": list(self.updated_fields),
            "stale_fields": list(self.stale_fields),
        })
        return result

    def __hash__(self) -> int:
        return hash((self.sequence, self.snapshot.timestamp))


class TelemetryHub:
    """Потокобезопасный atomically published snapshot + asyncio broadcast."""

    def __init__(
        self,
        stale_after_seconds: Optional[float] = None,
        max_subscribers: int = DEFAULT_MAX_SUBSCRIBERS,
        queue_maxsize: int = DEFAULT_QUEUE_MAXSIZE,
    ) -> None:
        if stale_after_seconds is None:
            stale_after_seconds = float(
                os.getenv("SUNLINK_TELEMETRY_STALE_SECONDS", DEFAULT_STALE_AFTER_SECONDS)
            )
        if stale_after_seconds <= 0:
            raise ValueError("stale_after_seconds must be positive")
        self._stale_after = float(stale_after_seconds)
        self._max_subscribers = max(1, max_subscribers)
        self._queue_maxsize = max(1, queue_maxsize)
        self._lock = threading.RLock()
        self._current: Optional[PublishedTelemetry] = None
        self._sequence = 0
        self._subscribers: Dict[int, asyncio.Queue] = {}
        self._next_token = 0
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._wakeup: Optional[asyncio.Event] = None
        self._task: Optional[asyncio.Task] = None

    # -- publish / read ------------------------------------------------------

    @staticmethod
    def _field_age(value, now: datetime) -> float:
        """Возраст конкретного значения; неразбираемое время не объявляется stale."""
        instant = parse_iso_timestamp(value.last_updated or value.timestamp)
        if instant is None:
            return 0.0
        return (now - instant).total_seconds()

    def _is_stale(
        self, snapshot: TelemetrySnapshot, status: Mapping[str, Any]
    ) -> bool:
        if snapshot.stale or not snapshot.connection_ok:
            return True
        reference = status.get("last_success") or snapshot.timestamp
        instant = parse_iso_timestamp(reference)
        if instant is None:
            # Неизвестное время не превращается в «свежо» или «устарело».
            return snapshot.stale
        age = (datetime.now(timezone.utc) - instant).total_seconds()
        return age > self._stale_after

    def publish(
        self,
        snapshot: TelemetrySnapshot,
        status: Optional[Mapping[str, Any]] = None,
    ) -> PublishedTelemetry:
        """Атомарно публикует новый snapshot и будит broadcast-задачу."""
        status_copy = dict(status or {})
        now = datetime.now(timezone.utc)
        updated_fields = tuple(sorted(
            name for name, value in snapshot.values.items()
            if not value.carried_over and value.quality == "valid"
        ))
        stale_fields = tuple(sorted(
            name for name, value in snapshot.values.items()
            if value.carried_over and self._field_age(value, now) > self._stale_after
        ))
        status_copy["updated_fields"] = list(updated_fields)
        status_copy["stale_fields"] = list(stale_fields)
        with self._lock:
            self._sequence += 1
            published = PublishedTelemetry(
                snapshot=snapshot,
                sequence=self._sequence,
                published_at=utc_now_iso(),
                source=snapshot.source.value,
                stale=self._is_stale(snapshot, status_copy),
                status=MappingProxyType(status_copy),
                updated_fields=updated_fields,
                stale_fields=stale_fields,
            )
            self._current = published
            loop, wakeup = self._loop, self._wakeup
        if loop is not None and wakeup is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._signal_wakeup)
            except RuntimeError:
                # Event loop уже закрыт; REST-потребители продолжают читать snapshot.
                pass
        return published

    def _signal_wakeup(self) -> None:
        wakeup = self._wakeup
        if wakeup is not None and not wakeup.is_set():
            wakeup.set()

    def current(self) -> Optional[PublishedTelemetry]:
        with self._lock:
            return self._current

    # -- broadcast lifecycle -------------------------------------------------

    async def start(self) -> None:
        """Создаёт единственную задачу broadcast в текущем event loop."""
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._task is not None and not self._task.done() and self._loop is loop:
                return
            self._loop = loop
            self._wakeup = asyncio.Event()
            self._task = asyncio.create_task(
                self._broadcast_loop(), name="telemetry-broadcast"
            )

    async def stop(self) -> None:
        """Отменяет broadcast и снимает все подписки без утечек задач."""
        with self._lock:
            task, self._task = self._task, None
            self._loop, self._wakeup = None, None
            subscribers = list(self._subscribers.values())
            self._subscribers.clear()
        for queue in subscribers:
            self._put_for_subscriber(queue, None)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _broadcast_loop(self) -> None:
        while True:
            wakeup = self._wakeup
            if wakeup is None:
                return
            await wakeup.wait()
            wakeup.clear()
            published = self.current()
            if published is None:
                continue
            with self._lock:
                subscribers = list(self._subscribers.values())
            for queue in subscribers:
                self._put_for_subscriber(queue, published)

    @staticmethod
    def _put_for_subscriber(queue: asyncio.Queue, item: Any) -> None:
        """Ограниченная очередь: медленный клиент теряет старые кадры, не блокируя."""
        try:
            if item is not None and queue.full():
                queue.get_nowait()
            queue.put_nowait(item)
        except (asyncio.QueueFull, asyncio.QueueEmpty, RuntimeError):
            pass

    # -- subscriptions -------------------------------------------------------

    def subscribe(self) -> Optional[Tuple[int, asyncio.Queue]]:
        """Возвращает (token, queue) или None при превышении лимита клиентов."""
        with self._lock:
            if len(self._subscribers) >= self._max_subscribers:
                return None
            token = self._next_token
            self._next_token += 1
            queue: asyncio.Queue = asyncio.Queue(maxsize=self._queue_maxsize)
            self._subscribers[token] = queue
            current = self._current
        if current is not None:
            self._put_for_subscriber(queue, current)
        return token, queue

    def unsubscribe(self, token: int) -> None:
        with self._lock:
            self._subscribers.pop(token, None)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def is_broadcasting(self) -> bool:
        with self._lock:
            return self._task is not None and not self._task.done()


# Единственный хаб на процесс: REST, WS и poller используют один объект.
hub = TelemetryHub()


__all__ = [
    "PublishedTelemetry",
    "TelemetryHub",
    "parse_iso_timestamp",
    "hub",
    "DEFAULT_STALE_AFTER_SECONDS",
    "DEFAULT_MAX_SUBSCRIBERS",
]
