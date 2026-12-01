# Stage 74 — Remaining Telemetry Completion

База: `ab9468084769a4a2164bb0b1ef7e1854bbcf60fa` (Stage 73 deployment report).
Только репозиторий и mock-тесты. Production backend, `.env`, feature flags, systemd, SQLite, инвертор, Ebyte и сеть не изменялись. FC06/FC16 и реальные Modbus-запросы не выполнялись.

## 1. Проверка уже читаемых данных

Четыре блока Stage 72 читают ровно 20 регистров:

| Блок | Диапазон | Декодируемые параметры | Неиспользованных confirmed-регистров |
|---|---|---|---|
| `pv_power` | 186–188 | PV1/2/3 power | нет |
| `pv_analog` | 108–114 | daily PV + PV1/2/3 voltage/current | нет |
| `pv_total` | 96–97 | total PV energy (DWORD) | 97 — high word DWORD, не отдельный параметр |
| `energy` | 70–77 | battery daily/total charge/discharge, grid daily import/export | 73/75 — high words DWORD |

**Вывод:** в уже читаемых FC03-ответах нет скрытых подтверждённых показателей, которые можно было бы подключить без новых запросов. All 18 параметров уже декодируются и доходят до snapshot/REST/WS.

## 2. Классификация недостающих показателей (A/B/C)

### A — реализовано безопасно

| Параметр | Адрес | Width/Sign | Scale | Единица | Источник | Confidence | Как подключено |
|---|---:|---|---:|---|---|---|---|
| Battery voltage | 183 | uint16 | 0.01 | V | Stage 64 catalog (`CONFIRMED_MODEL`), physically verified; `production_allowed=True`; upstream v0.7.0 family map | `CONFIRMED_MODEL` | Новый блок `battery_voltage` (count=1) за отдельным флагом `SUNLINK_TELEMETRY_BATTERY`, default **false** |

Регистр 183 не входит в список запрещённых/конфликтных адресов Stage 74 (182, 189, 190/191 не использовались). Confidence не повышался. Флаг не входит в legacy master `SUNLINK_STAGE64_EXTENDED`, поэтому включение master не активирует новый блок.

### B — кандидаты, требующие дополнительного подтверждения (НЕ активированы)

| Параметр | Адрес | Известная схема | Почему не включён |
|---|---:|---|---|
| Grid power | 169 | int16 ×1 или ×10 (runtime coarse detection в upstream `models.py:689-711`) | `CONFLICT`; масштаб зависит от прошивки, offline-доказательства для AM3 нет |
| Grid frequency | 79 (aka 0x004F) | uint16 ×0.01 Hz | `PARTIALLY_RESOLVED`; адрес не в `production_allowed_registers()`; Stage 62/64 divergence |
| Grid current | 164/165 | int16 ×0.01 A | `INDEPENDENT_SOURCE`, нет подтверждения Family/Model и transport compatibility |
| Load power | 178 | int16 ×1 W | `CONFLICT` с Stage 62 (там 175 как load); пользователь прямо запретил активацию 175/178 |
| Load daily/total energy | 84/85 | uint16/uint32 ×0.1 kWh | `CONFLICT` между Stage 62 (rejected) и upstream family map |
| Battery power/current | 190/191 | int16 ×1/×0.01 | явно запрещены в Stage 74; scale/sign conflict |
| Inverter output power | 175 | int16 ×1 W | `CONFLICT`semantics, запрещено |
| Peak shaving / zero export и др. | 232/233/206 | legacy write-концепции | READ-only этап; write-адреса исключены |

### C — недоступно / нерешаемый конфликт

- Battery temperature 182 — `CONFLICT`, нефизическая история, исключён адаптером.
- Battery status 189, grid relay 194 — value map/bit semantics не подтверждены; 189 конфликтует с PV4 в картах.
- DC/AC temperatures 90/91 — offset/formula conflict; пользователь запретил активацию.
- Grid voltage 150 — 75.8 В против ~231.7 В в таблице пользователя; остаётся «Перевіряється», в новые блоки не входит.
- BMS 0x0138+, battery modules 0x2730+N×0x26 — `UNKNOWN` transport compatibility через Ebyte; BLE-данные не являются доказательством Modbus-доступности.
- TOU 248–279 / 0x0100–0x0117 — `CONFLICT`,настройки не читать и не писать.
- 52 R/W control registers — полностью исключены.

Совпадение с upstream `single_phase_hybrid` не повышало confidence: это family-level карта, не доказательство для `SUN-12K-SG02LP1-EU-AM3`.

## 3. Реализованные изменения

Backend:
- `services/stage65_activation.py`: новый `GROUP_FLAGS["battery"]`, `LEGACY_GROUPS`, `BlockSpec("battery_voltage", 183, 1, ...)`, запись в `SPECS["battery"]`; legacy master flag не активирует новый блок.
- `server/tests/test_stage65_telemetry_activation.py`, `test_stage66_validation.py`, `test_stage72_block_polling.py`: обновлены под большой master-набор (4 блока) и явные production-флаги.
- `server/tests/test_stage74_remaining_telemetry.py` — новый, 6 тестов.

Android:
- Исходный код не менялся: `LiveRawDto.battery_voltage`, `WebSocketTelemetryMapper.batteryVoltage`, `InverterData.batteryVoltage` и карточки Home/Battery уже существуют и отображают значение, когда сервер его отдаёт.
- `app/src/test/java/.../Stage74BatteryVoltageTest.kt` — новый, 2 теста (реальное значение, 0 vs null/unavailable).

## 4. freshness и ошибки

Новый блок использует существующий путь: `decode_extended` → `TelemetryValue` → `_run_cycle` помечает `origin=extended_poll`, `last_updated=ts`, `carried_over=false`; при ошибке блока значение переносится со старым `last_updated` и `carried_over=true`. Ошибка battery блока не останавливает SOC и остальные четыре блока. Cooldown и `max_retries=0` унаследованы от Stage 72.

## 5. Тесты

Python: `python3 -m unittest discover -s tests -p 'test_*.py'` — **478/478 PASS** (было 472/472; +6 Stage 74). Новые проверки: default off и независимость battery flag, decode 5322 → 53.22 V с `physically_verified`, все регистры старых блоков уже декодированы, сохранение last_updated при timeout/error, REST/WS совпадение battery voltage, отсутствие новых blocked address.

Android: `./gradlew testDebugUnitTest --offline` — **320/320 PASS** (Stage 73: 318/318; +2 Stage 74). Paparazzi-эталоны не перезаписывались: визуальный дизайн не менялся.

## 6. Ограничения и риски

- `SUNLINK_TELEMETRY_BATTERY` выключен по умолчанию; на production не включался. Если его включить, будет 5 блоков и `jobs_per_cycle=4` → battery обновляется примерно раз в 60 с, остальные — в 30 с. Повышение `jobs_per_cycle` не производилось.
- Battery voltage физически подтверждён, но карты расходятся в `production_allowed` (register_metadata vs extended). Confidence `CONFIRMED_MODEL` сохранён без повышения.
- Все остальные показатели Grid/Load/Battery remain unavailable; это честно отражается в UI как «Недоступно»/«—».
- Реальный эффект new block на production не проверялся и не будет проверяться без отдельного разрешения.

## 7. Подтверждение безопасности

Production не затрагивался; FC06/FC16 и реальные запросы не выполнялись; второй poller/client не создан; адреса, масштабы и знаки не менялись; APK и Release не публиковались; `мобильное приложение.txt` сохранён.

Commit Stage 74 создаётся после отчёта; hash сообщается в финальном ответе.
