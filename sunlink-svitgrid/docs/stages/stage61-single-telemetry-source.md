# Stage 61 — единая серверная архитектура телеметрии

Дата: 2026-11-29. База: `b146d7a843a30744d0b672993b07e6c57ec64cf9` (Stage 60).
Production `192.168.25.20` и `sunlink.pp.ua:9443` **не изменялись**, не перезапускались, не деплоились. Ни одной Modbus-записи (FC06/FC16) не выполнялось; второй master/poller не создавался.

## 1. Исходное состояние

- Репозиторий `Ponamarenko/sunlink`, ветка `main`, HEAD = `b146d7a`, `origin/main` совпадал.
- Рабочее дерево чистое, кроме untracked `sunlink-svitgrid/мобильное приложение.txt` (файл пользователя не трогался).
- Источник телеметрии: `services/deye_polling_service.py` (один poller, FC03, реестр `_ACTIVE_POLLERS`), offline-источники `services/telemetry_sources.py`.
- Проблема: `GET /live`, `/api/live/raw`, `/api/telemetry/full`, `/api/telemetry/quality` вызывали `gateway.read_all_registers()`, а WS-эндпоинт запускал собственный `while True` + `read_all_registers()` + `sleep(5)` **на каждое соединение**. При N REST-клиентах и M WS-клиентах возникали лишние блокирующие FC03-циклы, event-loop блокировался, ответы получали `stale=True`, а старые данные могли нести время текущего запроса.

## 2. Архитектура после Stage 61

### 2.1 Владелец Modbus

`DeyePollingService` — единственный компонент, выполняющий FC03. Он:

- владеет `ReadOnlyModbusClient` и единственным transport;
- имеет реестр `_ACTIVE_POLLERS`: второй poller для того же инвертора запрещён (`PollerAlreadyRunning`);
- после каждого цикла через `publisher(snapshot, status)` публикует готовый snapshot в `TelemetryHub`;
- не знает о REST/WS и не держит соединения для клиентов.

`attach_to_gateway()` подключает publisher к gateway; физического чтения при attach не происходит. Создание gateway с уже готовым источником делает **одно** чтение при подключении (инициализация снимка), после чего REST/WS только читают hub.

### 2.2 Единый snapshot

`services/telemetry_hub.py`:

- `PublishedTelemetry` — immutable dataclass: `snapshot`, `sequence`, `published_at`, `source`, `stale`, `status` (mapping-only proxy);
- `TelemetryHub.publish()` — под блокировкой инкрементирует sequence, вычисляет stale и atomic меняет текущий объект. Старые `TelemetryValue` сохраняют свой `timestamp`; snapshot не перемаркируется;
- `TelemetryHub.current()` — получение последнего опубликованного snapshot без чтения регистров;
- `TelemetryHub.subscribe()/unsubscribe()` — до 50 подписчиков (настраивается), очереди `maxsize=2` с вытеснением самого старого кадра: медленный клиент не блокирует остальных;
- `TelemetryHub.start()/stop()` — единственная asyncio-задача broadcaster; `call_soon_threadsafe` безопасен при публикации из потока poller;
- порог устаревания: `SUNLINK_TELEMETRY_STALE_SECONDS`, по умолчанию **90 с** (3 штатных цикла по 30 с). Неразбираемое время не объявляется ни свежим, ни stale.

Снимок содержит все доступные измерения (`raw_value`, `normalized_value`, `unit`, `timestamp` каждого значения), `connection_ok`, `stale`, `error`, `inverter_id`, `source`, а в `status` poller — `last_success`, `last_error`, `error_count`, `missed_cycles`, `state`, `polling_running`, `extended_polling`. Confidence/quality/verification остаются в каждом `TelemetryValue` (расчётное `pv.total_power` теперь тоже несёт ключ `verification`, стабильная схема DTO).

### 2.3 REST и WebSocket

- `/live`, `/api/live/raw`, `/api/telemetry/full`, `/api/telemetry/quality`, `/status`, `/api/inverters`: читают `gateway.ensure_snapshot()` → `hub.current()`, не вызывают `read_all_registers()`. Для DEMO/mock (не владельцев Modbus) допускается ленивое обновление **одного** снимка при смене источника; FC03 оно не выполняет.
- `/ws`: при подключении получает текущий snapshot из очереди подписчика, затем ждёт broadcast. Никакого `sleep`, никакого polling на клиента, никакого удержания Modbus-соединения. В `finally` подписка снимается.
- Startup: один broadcaster + (только для offline demo/mock) задача обновления снимка раз в 5 с. Shutdown: отмена offline-задачи, останов broadcaster, снятие подписок, останов poller, закрытие БД.

### 2.4 Схема потоков

```
Modbus TCP (Ebyte) --FC03--> DeyePollingService (единственный owner)
                                   |
                      publish(snapshot, status)
                                   v
                          TelemetryHub (atomic, sequence)
                          /         |          \
                  REST handlers  WS broadcaster  history/SQLite
                  (read only)    (1 snapshot     (timestamps
                                 for all clients) from values)
```

## 3. Измерение количества опросов

Замер на mock FC03-транспорте (`tests/test_stage61_single_telemetry_source.py`, дополнительный in-process прогон с TestClient):

| Сценарий | FC03-запросов до Stage 61 | После Stage 61 |
|---|---:|---:|
| Подключение poller | 1 | 1 (инициализация снимка) |
| 20 REST-клиентов × 3 эндпоинта (`/api/live/raw`, `/api/telemetry/full`, `/status`) | 60+ | **+0** |
| 2 WS-клиента, по одному кадру каждый | 2+ (плюс каждые 5 с на клиента) | **+0** |
| Один broadcast на 2 клиента | нет | 1 snapshot, одинаковый `sequence` у обоих |

Количество Modbus-вызовов проверено счётчиком `MockFc03Transport.request_count` и patch `gateway.read_all_registers` с `side_effect=AssertionError` — REST/WS не вызывают его ни разу.

## 4. Изменения API и совместимость

Формат ответов не сломан: все прежние ключи сохранены. Добавлены только новые поля:

- `/status`: `stale`, `sequence`, `published_at`, `last_success`, `last_error`, `error_count`, `missed_cycles`, `polling_state`, `polling_running`, `extended_polling`;
- `/api/live/raw`: `stale`, `sequence`; `timestamp` теперь время цикла, а не время HTTP-запроса;
- `/api/telemetry/full`: `sequence`; `verification` у расчётного `pv.total_power`;
- `/api/telemetry/quality`: `connection_status`, `last_success`, `last_error`, `missed_cycles`, `polling_state`, `sequence`; `active_registers` берётся из статуса poller (при отсутствии — legacy `[184]`);
- кадра `/ws`: `sequence`; `timestamp` = timestamp цикла; `status` включает `stale` и статус poller.

Android DTO не менялись: новые ключи Gson игнорирует. Все telemetry-экраны продолжают читать `status.last_update`, `stale`, `categories` и `data` как раньше. Версионирование не потребовалось (аддитивные поля, без breaking changes).

## 5. Тесты Stage 61

Команда: `python3 -m unittest discover -s tests -p 'test_*.py'` из `sunlink-svitgrid/server`.

- **400/400 PASS** (389 существовавших + 11 новых `tests/test_stage61_single_telemetry_source.py`).
- Android: `./gradlew testDebugUnitTest --offline` — **BUILD SUCCESSFUL** (283 теста, без изменений кода Android).

Новые проверки с конкретным подтверждением:

| Требование | Тест | Подтверждение |
|---|---|---|
| Один poller | `test_only_one_poller_per_inverter_and_no_second_client` | повторный `start()` no-op, второй poller вызывает `PollerAlreadyRunning`, счётчик request_count > 0 |
| REST без лишних чтений | `test_rest_clients_do_not_trigger_modbus_reads` | 3×3 запроса с patch `read_all_registers` → request_count не изменился |
| WS без polling | `test_two_websocket_clients_share_one_snapshot_without_modbus_reads` | 2 клиента, одинаковые `sequence`/`data`, +1 sequence после publish, request_count не изменился |
| Broadcast | тот же тест | второй кадр получен обоими клиентами с одним sequence |
| Атомарность | `test_publication_is_atomic` | 600 чтений во время 60 публикаций из потоков: либо все поля, либо ни одного; sequence = 60 |
| Stale | `test_stale_uses_last_success_and_never_recycles_old_timestamps` | старый last_success → stale=true, timestamp остался старым; свежий → stale=false |
| Ошибка цикла | `test_cycle_error_is_published_as_stale_then_recovers_without_fake_history` | error snapshot → stale=true и 0 строк в БД; recovery → valid measurement |
| Восстановление | тот же тест | SOC=94, качество VALID, timestamp измерения = timestamp значения |
| Отключение WS | `test_disconnect_and_shutdown_leave_no_tasks_or_subscribers` | subscriber_count 1 → 0, `is_broadcasting()` false |
| Завершение | тот же тест | offline-задача отменена, broadcaster остановлен |
| История | `test_cycle_error...` + `test_quality_uses_published_poller_status` | stale-цикл не пишется; active_registers/polling_state приходят из published status |
| Контракт | `test_all_endpoints_keep_legacy_keys` | старые ключи на местах, `sequence` добавлен |
| READ-only | `test_no_write_endpoint_or_handler_call` | нет /write, /control, FC06/FC16; в gateway нет `await gateway.read_all_registers()` |

## 6. Изменённые файлы

1. `sunlink-svitgrid/server/services/telemetry_hub.py` — **новый**: `PublishedTelemetry`, `TelemetryHub`, глобальный `hub`.
2. `sunlink-svitgrid/server/services/deye_polling_service.py` — publisher hook, публикация каждого цикла (включая stale).
3. `sunlink-svitgrid/server/services/production_pipeline.py` — attach подключает publisher к hub.
4. `sunlink-svitgrid/server/deye_gateway.py` — `refresh_snapshot`, `publish_snapshot`, `ensure_snapshot`, offline-publisher; REST читает snapshot; WS broadcast; startup/shutdown.
5. `sunlink-svitgrid/server/domain/telemetry.py` — `verification` у расчётного `pv.total_power`.
6. `sunlink-svitgrid/server/tests/test_stage61_single_telemetry_source.py` — **новый**: 11 тестов.
7. `docs/stages/stage61-single-telemetry-source.md` — этот отчёт.

## 7. Оставшиеся риски (не исправлялись в Stage 61)

- `/api/stats/summary` всё ещё агрегирует все строки БД без фильтрации по `quality/source/stale` — это задача Stage 63; данные в history теперь честно помечены, но агрегация их не различает.
- `get_telemetry_quality` по-прежнему считает дублирующиеся category-алиасы; исправление изменило бы контракт — отложено до Stage 63.
- Конфликт карт регистров (90/91, 183/191, TOU 248–279) остаётся; Stage 62 должен подтвердить адреса/масштабы для AM3.
- CORS `allow_origins=["*"]` с `allow_credentials=True` — вопрос безопасности API, не телеметрии; требует отдельного решения владельца.
- Инициализация `hub` глобальна на процесс; при запуске двух gateway в одном процессе (только в теста) они делят hub — в production запускается один gateway.
- Реальный физический инвертор не опрашивался: проверка на mock/offline. Production-поведение после деплоя требует отдельного разрешения владельца.

## 8. Итог

Один poller владеет Modbus; REST и WS читают один атомарно опубликованный snapshot. Лишние FC03-циклы устранены (замер: +0 при 20 REST и 2 WS клиентах). Stale, ошибки, last_success и sequence честно публикуются. Все 400 backend-тестов и 283 Android-теста прошли. Production не тронут, записей в инвертор не было, APK/Release не публиковались.

Commit Stage 61 создан в ветке `main` после этого отчёта; фактический hash выводится в финальном сообщении (`git log -1 --grep='Stage 61'`).
