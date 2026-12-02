# Stage 75 — Battery Voltage Integration Without Polling Regression

База: `69aae338631cb0889f7f0d8319ea510be7d07942` (Stage 74).
Только репозиторий и mock-тесты. Production Stage 73/`7eee919` не затрагивался: сервер, `.env`, флаги, SQLite, оборудование и сеть не изменялись. Реальных Modbus-запросов и записей не было.

## 1. Фактическая проверка кода

- SOC (184) читался в `_run_cycle()` отдельным `read_register(184)` **до** extended-заданий; `ACTIVE_POLL_REGISTERS={184}`.
- Stage 74 добавил пятый блок `battery_voltage` (183), что при `jobs_per_cycle=4` дало бы обновление battery раз в 60 с и потенциально замедлило бы остальные задания.
- `battery_voltage` уже поддерживался Android: `LiveRawDto.battery_voltage`, `WebSocketTelemetryMapper`, `InverterData.batteryVoltage`, Home/Battery карточки. REST full/flat и WS уже отдавали поле, если оно было в snapshot.
- В уже  читаемых блоках скрытых полей нет (проверено Stage 74).

## 2. Реализованный алгоритм 183/184

Включение только прямым флагом `SUNLINK_TELEMETRY_BATTERY` (default **false**); master `SUNLINK_STAGE64_EXTENDED` его не активирует.

При включённом флаге:
1. Один FC03-запрос: `read_holding_registers(183, 2, unit_id=1)`.
2. `words[0]` → регистр 183: `decode_extended(183, [word])` → uint16 × 0.01 V, `confidence=physically_verified`, `origin="active_poll_merged"`.
3. `words[1]` → регистр 184: существующий `normalize_register(184, word, ACTIVE_POLL_REGISTERS[184])`, `origin="active_poll"` — семантика SOC не изменилась.
4. Отдельного чтения 184 в цикле **нет**; SOC не опрашивается дважды.
5. Пятый блок удалён из `BLOCK_SPECS`; очередь остаётся из четырёх заданий.

При error merged-запроса оба поля переносятся из `_last_active_values` с `carried_over=true` и собственным `last_updated`; `_persist()` пропускает перенесённые значения, чтобы не создавать новыезаписи измерений со старым временем.

## 3. Сохранение расписания Stage 72/73

| Параметр | Значение |
|---|---|
| Активный регистр | 184 (теперь внутри merged 183–184) |
| Extended blocks | 4: 186–188, 108–114, 96–97, 70–77 |
| `jobs_per_cycle` | 4 |
| `max_block` | 8 |
| Интервал | 30 с |
| FC03 за цикл | 4 extended + 1 merged = **5** (столько же, сколько было: 4 extended + 1 SOC) |
| Обновление PV/Energy/SOC | ~30 с, без регрессии |

Cooldown ошибок и `max_retries=0` у блоков сохранены.

## 4. Snapshot / REST / WebSocket / Android

- `battery_voltage` публикуется в immutable snapshot с отдельными `timestamp`, `last_updated`, `origin`, `carried_over`, `confidence`, `quality`.
- `/api/telemetry/full`, `/api/live/raw`, `/ws data` получают поле автоматически через `to_read_all_dict()` / `to_full_dict()`; контракты не менялись.
- Android-код не менялся: поддержка поля и все четыре состояния («Підтверджено», «Оновлюється», «Дані застарілі», «Недоступно») уже реализованы в Stage 63–70.

## 5. Изменённые файлы

1. `server/services/stage65_activation.py` — удалён battery block, добавлен `battery_voltage_enabled()`.
2. `server/services/deye_polling_service.py` — merged FC03 183–184, `_last_active_values`, skip carried rows in persistence.
3. `server/deye_gateway.py` — wiring `set_battery_voltage_enabled()` в `__main__`.
4. `server/tests/test_stage74_remaining_telemetry.py` — обновлён под merged read.
5. `server/tests/test_stage75_battery_voltage_integration.py` — новый, 8 тестов.
6. `docs/stages/stage75-battery-voltage-integration.md` — этот отчёт.

## 6. Тесты

Backend: `python3 -m unittest discover -s tests -p 'test_*.py'` — **486/486 PASS** (было 478/478; +8 Stage 75).

Проверено: merged FC03 декодирует оба регистра; изменение 183 не влияет на SOC; flag OFF/master не публикуют поле; flag ON отдаёт значение в snapshot/REST/WS; ошибка сохраняет оба последних значения и их timestamps; частичная ошибка блока не стирает PV/Energy/SOC; четыре блока и `jobs_per_cycle=4` без изменений; SOC не читается отдельно; второго Modbus-владельца нет.

Android: `./gradlew testDebugUnitTest --offline` — **320/320 PASS** (без изменений). Существующие `Stage74BatteryVoltageTest` (2) и `Stage70FlickerFixTest` покрывают DTO/mapping/null/freshness; Android-исходники не менялись, Paparazzi-эталоны не перезаписывались.

## 7. Ограничения и риски

- На production флаг по-прежнему выключен; новый путь чтения там не активен до отдельного согласованного deployment.
- `decode_extended(183)` использует существующую ExtendedRegister confidence `PHYSICALLY_VERIFIED`; confidence не повышался искусственно.
- При объединённом чтении ошибка 183/184 лишает свежести сразу оба поля — это честно и не маскируется; предыдущие значения остаются с прежним `last_updated`.

## 8. Подтверждение безопасности

Production, `.env`, feature flags, systemd, SQLite, TLS/DNS/Ebyte/инвертор не менялись. FC06/FC16 и реальные Modbus-запросы не выполнялись. Второй poller/client не создан. APK и Release не публиковались. `мобильное приложение.txt` сохранён.

Commit Stage 75 создаётся после отчёта; hash сообщается в финальном ответе.
