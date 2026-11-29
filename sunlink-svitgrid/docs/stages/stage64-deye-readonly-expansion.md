# Stage 64 — Deye READ-ONLY Telemetry Expansion

База: `68d6764f303a96b6e5fd445b299e9f89fd8a7cca` (Stage 63).
Production, `.env`, SQLite, gateway, poller, Ebyte, сеть и инвертор не изменялись. modbus-записей и физических опросов не было. APK/Release не публиковались. Stage 65 не начинался.

## 1. Что обнаружено в Stage 63

- Единственный владелец Modbus — `DeyePollingService`, активная карта по-прежнему `{184}`.
- Snapshot immutable, sequence/stale/last_success/last_error сохранены; Stage 63 добавил `carried_over`, `last_updated`, `origin`, `updated_fields`, `stale_fields`.
- REST/WS получают данные только из `TelemetryHub`; нового  Modbus-клиентов в handlers нет.
- Android DTO/Model/Repository/ViewModel получают все поля Stage 63, включая `pv_total_power`, `grid_power`, `load_power`.

Внешний источник B: `https://github.com/maxbanton/hass-deye-local`, изученный commit `8658e8604b3f756348cd895e2a6cd429c6d060e0`, лицензия **MIT**. Использован только как технический справочник; код HA, entity/карточки/UI, Bluetooth-WiBLE и HA-зависимости **не переносились**. Реализация SunLink собственная.

**Важное-limiting:** таблица живых параметров (источник A) не была приложена к сообщению в виде файла/текста. Сопоставление выполнено по источнику B; счётчики точно совпали с описанием пользователя: `57` read-only inverter + `39` (3×13) battery-module + `52` R/W control = `148`. Требуется перекрёстная сверка с исходной таблицей пользователя, если она будет предоставлена.

## 2. Разрешение противоречия SOC

Фактическое положение по коду:

1. Источник — регистр `184` (0x00B8), `ACTIVE_POLL_REGISTERS={184}`, единственный реальный FC03 в default production.
2. `normalize_register(184, ...)` → `TelemetryValue("battery_soc", ...)`, confidence `corroborated`, origin `active_poll`, `carried_over=false`.
3. Snapshot содержит `battery.soc`; REST: `batt_soc`, `battery_soc`, `battery.soc`, WS: `battery_soc`.
4. Android: `LiveRawDto.batt_soc`, `WsMeasurementDto`, `InverterData.batterySoc`, `TelemetryFullDto.battery.soc`, экраны Home/Battery/Diagnostics/All Parameters.
5. Противоречие было только в формулировке финального сообщения Stage 63 («все значения null»), хотя в отчёте была оговорка про `battery_soc`. Исправлено в `docs/stages/stage63-telemetry-pipeline-completion.md`: явно указано, что SOC — живое значение, а остальные поля контрактно доступны, но `null` при выключенном extended polling.

Никакой подмены значением не производилось.

## 3–6. Сопоставление 96 read-only параметров

Канонический файл: `docs/stages/stage64-parameter-catalog.json` (96 записей, schema v1). Поля: `id`, `name`, `category`, `addresses`, `register_address`, `register_count`, `width_bits`, `data_type`, `signed`, `byte_order`, `word_order`, `scale`, `offset_raw`, `unit`, `confidence`, `source`, `model_scope`, `transport`, `polling_group`, `android_mapping`, `status`, `notes`.

| Категория | Количество |
|---|---:|
| Inverter/PV/Battery/Grid/Load/Energy/Status/BMS/Temperature/Other (57 params) | 57 |
| BatteryModule (3 модуля × 13) | 39 |
| **Итого read-only** | **96** |
| Исключено R/W control | 52 |

 Confidence:

| confidence | количество |
|---|---:|
| `CONFIRMED_MODEL` | 5 (183, 184, 186, 187, 188) |
| `CONFIRMED_FAMILY` | 16 |
| `INDEPENDENT_SOURCE` | 13 |
| `CODE_ONLY` | 0 |
| `INFERRED` | 0 |
| `CONFLICT` | 23 |
| `UNKNOWN` | 39 (все battery-module) |

Ключевые сверки адресов (десятичные ← hex из источника B):

| Адрес | Источник B | Stage 62 | Статус Stage 64 |
|---:|---|---|---|
| 184 (0x00B8) | Battery SOC | CONFIRMED_MODEL, active | Implemented до Android |
| 183 (0x00B7) | Battery voltage | CONFIRMED_MODEL | Prepared, flag off |
| 191 (0x00BF) | Battery current, coarse | CONFLICT (scale) | Blocked / conflict |
| 190 (0x00BE) | Battery power | CONFLICT (×1/×0.1, sign) | Blocked / conflict |
| 169 (0x00A9) | Grid power, coarse | CONFLICT (×10/×1) | Blocked / conflict |
| 178 (0x00B2) | Load power | отсутствует в Stage 62; 175=Inverter power | CONFLICT |
| 175 (0x00AF) | Inverter power | Stage 62: Load power | CONFLICT |
| 186–188 (0x00BA–BC) | PV1–3 power, U16 | CONFIRMED_MODEL (S_WORD conflict) | Prepared / conflict by signedness |
| 109–114 (0x006D–72) | PV1–3 V/I | family | Prepared, flag off |
| 79 (0x004F) | Grid frequency | Stage 62: 192 | CONFLICT |
| 192 (0x00C0) | Load frequency | Stage 62: Grid frequency | CONFLICT |
| 90/91 | inverter temperature offset 1000 raw | CONFLICT | Blocked |
| 78–82 | DWORD energy 78→80, 81→82 | family/conflict | Prepared / partial conflict |
| 97,164–174,182,189,194 | дополнительные кандидаты | mix | prepared/blocked per confidence |
| 0x0138–0x0140 | BMS (9 полей) | сейчас нет | UNKNOWN transport |
| 0x2730 + N×0x26 | battery modules (13×3) | сейчас нет | UNKNOWN transport |
| 248–279 / 0x0100–0x0117 | TOU | CONFLICT | не читать, не писать |

BLE RSSI в каталог не включён: это Bluetooth-транспорт, а не регистр инвертора.

## 7–10. Состояние внедрения

- **Полностью реализован до Android:** `battery_soc` (184) — живое значение, контракт REST/WS и UI сохранены.
- **Подготовлено, feature flag выключен:** `services/stage64_groups.py` — описания групп `pv_strings`, `grid_ct`, `battery`, `energy`, `bms`, `battery_modules`, `inverter_status`; чистый decoder signed/unsigned 16/32-bit LW_HW; `build_read_plan()` возвращает пустой план при `SUNLINK_STAGE64_EXTENDED` не задан (по умолчанию). При включении флага автоматически активируются только `CONFIRMED_FAMILY/MODEL` группы; `CONFLICT`/`UNKNOWN` остаются заблокированными. Новый transport, poller или процесс не создаётся; код не подключён к активному опросу.
- **Заблокировано:** 23 `CONFLICT` и 39 `UNKNOWN` battery-module/BMS; TOU 248–279; все R/W-элементы (52).
- **Невозможно подтвердить через текущий Ebyte TCP:** область `0x2730 + N×0x26` и, вероятно, `0x0138` BMS — нет доказательства, чточерез эти  адреса доступны через наш RS485-LAN transport. Оставлено `UNKNOWN`,не повышался confidence.
- **Android подготовлен:** `InverterData` и `LiveRawDto` получили опциональные поля (`pv4Power`, `loadVoltage`, `loadFrequency`, `inverterPower`, `generatorPower`, `bmsSoc`, `bmsVoltage`, `bmsCurrent`, `bmsChargeVoltage`, `bmsDischargeVoltage`); `WsToFullFieldMap` и мапперы умеют их принимать. При отсутствии данных значения остаются `null`; фиктивных чисел нет. Новые экраны и косметика не добавлялись.

## 11. Тесты

Backend: `python3 -m unittest discover -s tests -p 'test_*.py'` — **439/439 PASS** (было 428/428 в Stage 63; +11 новых Stage 64). Новые проверки: 96/57/39/52 счётчики, confidence-распределение, SOC, конфликтные адреса, battery modules `UNKNOWN`, исключённые R/W-адреса, feature flag по умолчанию выключен, plan пуст, при flag on не включаются CONFLICT/UNKNOWN, только FC03 и без второго owner, signed/unsigned/32-bit/word order, отказ от zero при невалидных словах.

Android: `./gradlew testDebugUnitTest --offline` — **295/295 PASS** (было 290/290 в Stage 63; +5 новых Stage 64). Paparazzi-эталоны не менялись.

## 12. Изменённые файлы

1. `docs/stages/stage64-parameter-catalog.json` — новый, 96 read-only параметров
2. `docs/stages/stage64-deye-readonly-expansion.md` — этот отчёт
3. `sunlink-svitgrid/server/services/stage64_groups.py` — новый, группы и decoder
4. `sunlink-svitgrid/server/tests/test_stage64_readonly_expansion.py` — новый, 11 тестов
5. `docs/stages/stage63-telemetry-pipeline-completion.md` — уточнение SOC
6. `app/src/main/java/com/sunlink/svitgrid/data/model/InverterData.kt`
7. `app/src/main/java/com/sunlink/svitgrid/data/dto/ApiResponse.kt`
8. `app/src/main/java/com/sunlink/svitgrid/data/repository/DataRepository.kt`
9. `app/src/main/java/com/sunlink/svitgrid/data/dto/WebSocketDto.kt`
10. `app/src/main/java/com/sunlink/svitgrid/data/map/WsToFullFieldMap.kt`
11. `app/src/test/java/com/sunlink/svitgrid/integration/Stage64TelemetryExpansionTest.kt` — новый

## 13. Подтверждение безопасности

- FC06/FC16 и любые записи отсутствуют; исходный код `stage64_groups.py`проверен: нет `ModbusTcpClient`, FC06, FC16, threading.
- Второй poller/client/процесс не создан; активная карта `{184}` не менялась; feature flag по умолчанию выключен и не включён в production.
- REST/WS по-прежнему читают только hub; snapshot immutable; Stage 63 freshness-semantics сохранена.
- Production, `.env`, SQLite, инвертор, Ebyte, MikroTik, firewall, NAT, DNS, TLS не изменялись.
- `мобильное приложение.txt` сохранён.
- APK и GitHub Release не публиковались. Stage 65 не начинался.

Commit Stage 64 создаётся после этого отчёта; hash сообщается в финальном ответе.
