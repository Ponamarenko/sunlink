# Stage 95 — AM3 Read-Only Physical Verification Tooling

База: `e3101aa` (Stage 94). Production, `.env`, auth, Modbus, polling, Web, Android — **не менялись**. FC06/FC16 и записи не выполнялись.

## 1. Архитектура и решение

Изучены `DeyePollingService` (владелец `_client` + `_cycle_lock`, цикл `_run_cycle`, extended jobs), `modbus_tcp_transport.py` (один FC03-запрос = одно соединение, `StaleReplyError`, счётчики), `ReadOnlyModbusClient.read_with_details()`, `telemetry_hub.py` (один publisher), Stage 94 evidence and physical-verification procedure.

Диагностика реализована **внутри существующего владельца**: `DeyePollingService.attach_am3_diagnostics()` создаёт `DiagnosticSession(self._client, self._cycle_lock)` — тот же клиент и тот же lock, без второго transport/клиента и без параллельных запросов. Сессия **выключена по умолчанию**; включается только локальным `enable("owner_action")`. Расписание polling и extended-задания не меняются; автоматического запуска и сетевого endpoint'а нет.

## 2. Изменённые файлы

- `server/modbus/am3_diagnostics.py` (new): `DiagnosticSession`, `RawRead`, `LcdObservation`, `DiagnosticRejected`, `classify_error`, `session_from_json`, константы `UNIT_ID_ALLOWLIST=(1,2,3)`, `ALLOWED_FUNCTIONS=(3,4)`, `MAX_REGISTERS_PER_READ=8`, `MAX_REQUESTS_PER_SESSION=24`, `DIAGNOSTIC_GROUPS` (210–211, 230–233, 248–279 разбито на 4×8, 256, 268).
- `server/services/deye_polling_service.py`: `attach_am3_diagnostics()`, property `am3_diagnostics`, поле `_am3_diagnostics=None`.
- `server/scripts/am3_diagnostic_report.py` (new): офлайн-экспорт JSON/CSV из сохранённой сессии + LCD CSV; **не открывает Modbus**.
- `server/tests/test_am3_diagnostics.py` (new, 13 тестов).
- `docs/research/am3-diagnostic-procedure.md` (new): точная инструкция одной сессии на реальном AM3.
- `docs/stages/stage95-am3-diagnostic-tooling.md` — отчёт.

## 3. Безопасность и ограничения

- FC04 в allowlist, но явно отвергается: единственный владелец — FC03-транспорт; второго клиента для «поддержки FC04» не создаём. FC06/FC16 и любые write-методы в модуле отсутствуют (тест сканирует исходник на `write_register`, `sendall`, `ModbusTcpTransport(`, `socket.create_connection`).
- Unit ID только 1/2/3, **авто-перебор запрещён**; `check_unit()` — одно чтение 184 на явно выбранном адресе. Ответ другого устройства не считается подтверждением без LCD-сверки.
- Диапазоны: адрес 0–0xFFFF, count 1–8, бюджет 24 запроса, фиксированные группы. Неизвестная группа / адрес вне ranges → `DiagnosticRejected`.
- Ошибки разделяются на `timeout`, `disconnect`, `stale_reply`, `protocol_error`, `other_error`; при ошибке raw-значение **не записывается**.
- Raw 16-bit слова без масштаба, знака и единиц; в отчёте `confidence = RAW_ONLY — no register semantics confirmed`. Никаких новых значений в рабочем каталоге телеметрии.
- На productionDiagnostic требует явной остановки `sunlink-https.service` на время сессии (иначе два активных пользователя Modbus) — это описано в процедуре; код расписания не меняется. Контрольной точки для удалённого включения нет.

## 4. Тесты

| Набор | Результат |
|---|---|
| `tests/test_am3_diagnostics.py` | **13/13 OK** |
| Backend `unittest discover` | **533/533 OK** (было 520; +13) |

Покрыто: режим выключен по умолчанию и явный opt-in; Unit ID allowlist и отсутствие перебора; FC03/FC04 allowlist и отказ FC04; ограничения диапазона/количества/бюджета; фиксированность групп и разбиение 248–279; raw-значения без интерпретации; разделение 5 классов ошибок; повторяемость/стабильность/различия Unit ID; LCD-журнал; экспорт/импорт JSON+CSV с сохранением счётчиков; отсутствие второго клиента и write-кода; привязка к существующему `_client`/`_cycle_lock` poller'а.

Web (68/68) и Android (347/347) не менялись — регрессий нет.

## 5. Точная инструкция одной сессии

Полная процедура — `docs/research/am3-diagnostic-procedure.md`. Кратко:

1. Разрешение владельца, фиксация даты/оператора/версии прошивки; убедиться, что инвертор standalone (иначе `Modbus SN` 01/02/03 из AM3 manual).
2. `systemctl stop sunlink-https.service` — явное локальное действие, чтобы не было второго активного пользователя Modbus.
3. В каталоге backend в venv: `DataSourceConfig.from_env()` → `build_production_poller(cfg)` → `poller.attach_am3_diagnostics()` → `session.enable("operator …, local bench AM3")` → один явно выбранный `check_unit(1)` → `read_group()` для 210–211, 230–233, 256, 268, 248–279 → `print(session.export_json())` → `poller.close()`.
4. `systemctl start sunlink-https.service`.
5. Заполнить `lcd.csv` вручную (время, режим, подпись/значение LCD, Unit ID, raw, адрес, условия), не меняя настроек инвертора.
6. `python3 scripts/am3_diagnostic_report.py session.json --lcd lcd.csv --out-json report.json --out-csv raw.csv`.
7. Сверить LCD↔raw, повторяемость и Unit ID; только после отдельного evidence-документа решать вопрос о повышении confidence.

## 6. Rollback и границы

Rollback: `git revert` commit'а Stage 95. Production не изменялся; сервис не перезапускался; `.env`, auth, Ebyte/MikroTik, TLS/DNS, Android, Web, APK не тронуты; второго Modbus-клиента не создано; polling schedule не изменён.

**Ограничение:** инструмент не может безопасно «просто включиться на работающем production» без остановки сервиса — это осознанно;используется локальная сессия с единственным владельцем Modbus. Никакие данные не попадают в рабочую телеметрию.

**Статус: READY (repo-only).** Инструмент готов к физической проверке AM3, но саму сессию на реальном инверторе никто не проводил — она требует отдельного разрешения и присутствия оператора.
