# Stage 65 — READ-ONLY Telemetry Activation (PV / Grid / Load / Energy)

База: `3d25d2fbae72c3baf64f2c15e423a5120a94fe7a` (Stage 64).
Production, `.env`, SQLite, gateway, poller, Ebyte, инвертор, сеть — не изменялись. FC06/FC16 и физических запросов не было. APK/Release не публиковались. Stage 66 не начинался.

## 1. Что реализовано

Вместо подготовительного `stage64_groups.py` добавлен рабочий модуль `services/stage65_activation.py`:

- независимые feature flags `SUNLINK_TELEMETRY_PV`, `SUNLINK_TELEMETRY_GRID`, `SUNLINK_TELEMETRY_LOAD`, `SUNLINK_TELEMETRY_ENERGY`, **все по умолчанию `false`**;
- совместимость с `SUNLINK_STAGE64_EXTENDED` как master-flag (включает все подтверждённые группы);
- `build_jobs()` создаёт `ReadJob` только для адресов из `production_allowed_registers()` и не включает ни один из `BLOCKED_ADDRESSES`;
- `attach_to_poller()` добавляет задания в **тот же** `DeyePollingService` через новый `attach_more_jobs()` / `ExtendedJobQueue.extend()` — новый client, transport, poller и поток не создаются;
- в `__main__` physical-ветки вызов `attach_to_poller(poller)` — no-op при выключенных флагах.

Stage 64 api и `stage64_groups.py` сохранены без изменений.

## 2. Реализованные группы и параметры

| Группа | Флаг | Параметры | Кол-во | Confidence |
|---|---|---|---:|---|
| PV | `SUNLINK_TELEMETRY_PV` | `pv1/2/3_voltage` 109/111/113; `pv1/2/3_current` 110/112/114; `pv1/2/3_power` 186/187/188; `daily_pv_energy` 108; `total_pv_energy_low` 96 (2 words) | 11 | 3 × `CONFIRMED_MODEL`, 8 × `CONFIRMED_FAMILY` |
| GRID | `SUNLINK_TELEMETRY_GRID` | `grid_voltage_l1` 150 | 1 | `CONFIRMED_FAMILY` |
| LOAD | `SUNLINK_TELEMETRY_LOAD` | — (все кандидаты `CONFLICT` или `INDEPENDENT_SOURCE`) | 0 | — |
| ENERGY | `SUNLINK_TELEMETRY_ENERGY` | `daily_battery_charge` 70; `daily_battery_discharge` 71; `total_battery_charge_low` 72 (2 words); `total_battery_discharge_low` 74 (2 words); `daily_grid_import` 76; `daily_grid_export` 77 | 6 | `CONFIRMED_FAMILY` |

**Итого реализовано 18 параметров** (3 `CONFIRMED_MODEL`, 15 `CONFIRMED_FAMILY`). Все 18 проходят полную цепочку `Modbus → DeyePollingService → snapshot → REST/WS → Android DTO → Model → Repository → ViewModel` и покрыты тестами. В default-конфигурации флаги выключены, поэтому реальные чтения этих адресов не выполняются.

`INDEPENDENT_SOURCE` в активные группы не включён: для него требуется дополнительное подтверждение. В каталоге Stage 64 таких параметров 13, они остаются подготовленными, но заблокированными.

## 3. Что исключено и почему

| Адрес | Причина |
|---:|---|
| 79 / 192 | conflicting grid/load frequency semantics |
| 84 / 85 | Load energy conflict between Stage 62 (rejected) and Source B |
| 90 / 91 | temperature offset conflict |
| 169 | grid power scale ×10 vs ×1 |
| 175 / 178 | Inverter power vs Load power conflict |
| 182 | excluded by adapter / non-physical history |
| 189 | battery status vs PV4 conflict |
| 190 / 191 | battery power current scale/sign conflicts |
| 81 / 82 | not in production allowlist |
| 156 / 157 / 193 | INDEPENDENT_SOURCE without extra confirmation |
| 312+ BMS, 0x2730+ modules | UNKNOWN transport compatibility via Ebyte |
| 248–279 TOU | CONFLICT, read/write forbidden |

Ни один конфликтующий адрес не попал в `build_jobs()` — это отдельно проверено тестом.

## 4. Freshness и цепочка

- Каждое новое значение приходит через `ExtendedJobQueue.decode()` → `TelemetryValue` с исходным `timestamp`; Stage 63 poller ставит `origin="extended_poll"`, `carried_over=false`, `last_updated=ts` только для реально прочитанных в цикле заданий.
- ~~При круговом опросе вопросы с `jobs_per_cycle=4` и интервалом 30 с: PV обновляется примерно раз в 82 с, ENERGY ~45 с, GRID ~30 с. При одновременном включении всех трёх групп (18 заданий) полный круг ~135 с.~~ **Коррекция Stage 66:** фактически `attach_more_jobs()` создавал очередь с `jobs_per_cycle=2`, поэтому реальные значения были 180/90/30/270 с. После исправления Stage 66 (`jobs_per_cycle=4`) — 90/60/30/150 с. Подробности в `stage66-telemetry-validation.md`.
- `TelemetryHub` продолжает публиковать `sequence`, `stale`, `last_success`, `last_error`, `updated_fields`, `stale_fields`; `carried_over` позволяет честно отличать старые extended-значения от новых. REST и WS читают один и тот же snapshot; лишних FC03 из handlers нет.

## 5. Android

Android-сущности PV/Grid/Energy уже существовали с Stage 60–64, поэтому новых экранов и  не добавлялось. Тестами подтверждено, что все 18 параметров из REST и WS доходят до `InverterData`, `TelemetryFullDto`, `MainViewModel`; единицы, знак, `0`, `null` и stale различаются. `loadPower` остаётся `null`, пока не будет снят конфликт 175/178.

## 6. Тесты

Backend: `python3 -m unittest discover -s tests -p 'test_*.py'` — **447/447 PASS** (было 439/439 в Stage 64; +8 новых Stage 65).

Android: `./gradlew testDebugUnitTest --offline` — **300/300 PASS** (было 295/295 в Stage 64; +5 новых Stage 65). Paparazzi-эталоны не менялись. Первый прогон выявил опечатку в новом тесте (`loadPower` вместо `pLoad`); исправлено, повторный прогон зелёный.

Проверки Backend: флаги по умолчанию выключены, независимость групп, legacy-совместимость, отсутствие заблокированных адресов, только FC03 и `production_eligible`, concret decode 16/32-bit и signedness, реальный mock read через существующий poller, `origin/carried_over`, отсутствие дополнительных чтений из REST/WS, второй poller запрещён, в исходниках нет write/ModbusTcpClient.

## 7. Изменённые файлы

1. `sunlink-svitgrid/server/services/stage65_activation.py` — новый
2. `sunlink-svitgrid/server/services/extended_queue.py` — `extend()`
3. `sunlink-svitgrid/server/services/deye_polling_service.py` — `attach_more_jobs()`
4. `sunlink-svitgrid/server/deye_gateway.py` — подключение групп в physical-ветке
5. `sunlink-svitgrid/server/tests/test_stage65_telemetry_activation.py` — новый, 8 тестов
6. `app/src/test/java/com/sunlink/svitgrid/integration/Stage65TelemetryActivationTest.kt` — новый, 5 тестов
7. `docs/stages/stage65-telemetry-activation.md` — этот отчёт

Stage 64 catalog не менялся: новые доказательства для повышения confidence не получены, таблица A по-прежнему недоступна как файл, прямое сопоставление с ней не выполнялось.

## 8. Безопасность

- Ни одного FC06/FC16 или write-вызова; исходники проверены тестами.
- Второй poller/client/процесс не создан; активная карта осталась `{184}`; флаги выключены.
- Production backend, `.env`, SQLite, Ebyte, инвертор, MikroTik/firewall/NAT/DNS/TLS не изменялись и не перезапускались.
- `мобильное приложение.txt` сохранён.
- APK и GitHub Release не публиковались. Stage 66 не начинался.

Commit Stage 65 создаётся после отчёта; hash сообщается в финальном ответе.
