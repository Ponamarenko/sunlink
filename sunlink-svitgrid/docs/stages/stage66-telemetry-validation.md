# Stage 66 — Telemetry Validation & Safe Activation Readiness

База: `7a85ff9f64b19f63f5822ae49bf3b484a05aaa5e` (Stage 65).
Production, `.env`, SQLite, gateway, poller, Ebyte, инвертор и сеть не изменялись. FC06/FC16, реальные Modbus-опросы, APK и Release отсутствовали. Stage 67 не начинался.

## 1. Состояние 18 параметров Stage 65

Пять состояний различаются строго:

1. **Реализовано в коде** — все 18.
2. **Проверено mock-тестом** — все 18 (raw fixtures + decoder + REST/WS/Android).
3. **Подтверждено для модели/семейства** — 3 `CONFIRMED_MODEL` (186/187/188) и 15 `CONFIRMED_FAMILY`.
4. **Реально опрашивается на оборудовании** — только `battery_soc` (184); 18 новых параметров **не опрашиваются**, флаги выключены.
5. **Отображается с реальным значением в Android** — только `battery_soc`; остальные имеют реальное значение только в mock-тестах при включённых флагах.

| Параметр | Регистр | Width | Sign | Scale | Единица | Confidence | Backend/REST/WS | Android | Флаг |
|---|---:|---:|---|---:|---|---|---|---|---|
| `pv1_voltage` | 109 | 16 | unsigned | 0.1 | V | FAMILY | `pv1_voltage` | `pv1Voltage` | PV |
| `pv1_current` | 110 | 16 | unsigned | 0.1 | A | FAMILY | `pv1_current` | `pv1Current` | PV |
| `pv2_voltage` | 111 | 16 | unsigned | 0.1 | V | FAMILY | `pv2_voltage` | `pv2Voltage` | PV |
| `pv2_current` | 112 | 16 | unsigned | 0.1 | A | FAMILY | `pv2_current` | `pv2Current` | PV |
| `pv3_voltage` | 113 | 16 | unsigned | 0.1 | V | FAMILY | `pv3_voltage` | `pv3Voltage` | PV |
| `pv3_current` | 114 | 16 | unsigned | 0.1 | A | FAMILY | `pv3_current` | `pv3Current` | PV |
| `pv1_power` | 186 | 16 | unsigned | 1 | W | MODEL | `pv1_power` | `pv1Power` | PV |
| `pv2_power` | 187 | 16 | unsigned | 1 | W | MODEL | `pv2_power` | `pv2Power` | PV |
| `pv3_power` | 188 | 16 | unsigned | 1 | W | MODEL | `pv3_power` | `pv3Power` | PV |
| `daily_pv_energy` | 108 | 16 | unsigned | 0.1 | kWh | FAMILY | `daily_pv_energy` → `pv.daily_energy` | `dailyPvEnergy` | PV |
| `total_pv_energy_low` | 96 | 32 LW_HW | unsigned | 0.1 | kWh | FAMILY | `total_pv_energy_low` → `pv.total_energy` | `totalPvEnergy` | PV |
| `grid_voltage_l1` | 150 | 16 | unsigned | 0.1 | V | FAMILY | `grid_voltage_l1` | `gridVoltageL1` | GRID |
| `daily_battery_charge` | 70 | 16 | unsigned | 0.1 | kWh | FAMILY | `daily_battery_charge` | `dailyBatteryCharge` | ENERGY |
| `daily_battery_discharge` | 71 | 16 | unsigned | 0.1 | kWh | FAMILY | `daily_battery_discharge` | `dailyBatteryDischarge` | ENERGY |
| `total_battery_charge_low` | 72 | 32 LW_HW | unsigned | 0.1 | kWh | FAMILY | `total_battery_charge_low` | `totalBatteryCharge` | ENERGY |
| `total_battery_discharge_low` | 74 | 32 LW_HW | unsigned | 0.1 | kWh | FAMILY | `total_battery_discharge_low` | `totalBatteryDischarge` | ENERGY |
| `daily_grid_import` | 76 | 16 | unsigned | 0.1 | kWh | FAMILY | `daily_grid_import` → `grid.import_energy` | `dailyGridImport` | ENERGY |
| `daily_grid_export` | 77 | 16 | unsigned | 0.1 | kWh | FAMILY | `daily_grid_export` → `grid.export_energy` | `dailyGridExport` | ENERGY |

Источник всех декодирований: `domain/extended_register_map.py` + `ExtendedJobQueue.decode()` (`decode_extended`). все поля REST/WS сохраняют `timestamp`, `origin`, `carried_over`, `last_updated`; в Android они копируются в `MeasurementValueDto`.

## 2. Классификация конфликтов

| Конфликт | Решение | Основание |
|---|---|---|
| A — Grid power 169 (`×10` vs `×1`) | `STILL_CONFLICT` | Source B `models.py:689-711` определяет coarse-множитель ** runtime** из баланса `grid+inverter=load`; offline доказательства для AM3 нет |
| B — Battery power/current 190/191 | `PARTIALLY_RESOLVED` | Source B `models.py:714-729`: signed S16 + runtime coarse-детектор тока; знак заряд/разряд для AM3 не доказан |
| C — Frequency 79 / 192 | `PARTIALLY_RESOLVED` | Source B `models.py:756,761`: 79=grid, 192=load; совпадает с таблицей A; 192 отсутствует в production allowlist и в Stage62 помечен как grid |
| D — Load energy 84/85 | `PARTIALLY_RESOLVED` | Source B `models.py:793-794` против rejected-статуса Stage62; адреса не в allowlist |
| E — Inverter 175 / Load 178 | `PARTIALLY_RESOLVED` | Source B `models.py:678-680` и таблица A согласны (175=inverter, 178=load), но Stage62 даёт другую семантику 175; signedness AM3 не доказана |
| F — Temperature 90/91 | `RESOLVED_FAMILY` | Source B `temperature()` = `(raw-1000)*0.1`, Stage62 `raw*0.1-100` — тождественно. Декодирование разрешено, но адреса не в allowlist |
| G — Status 194/189/182 | `STILL_CONFLICT` | grid relay (bit), battery status без value map, 182 с не физически history — разные понятия |

Ни один `CONFLICT`/`UNKNOWN` не активирован. 52 R/W элемента остаются исключёнными. Таблица A по-прежнему недоступна как оригинальный файл:использованы только зафиксированные в Stage 64 сведения, новые raw-значения не выдумывались.

## 3. Исправленный scheduler

**Обнаруженная проблема:** `attach_more_jobs()` создавал `ExtendedJobQueue` с default `jobs_per_cycle=2`, поэтому оценки Stage 65 (82/45/30/135 с) были занижены. Stage 66 явно задаёт `jobs_per_cycle=4`.

Фактическое время при интервале 30 с (проверено `scheduler_timing()`):

| Группа | Заданий | Старый расчёт (2/цикл) | Факт после исправления (4/цикл) |
|---|---:|---:|---:|
| PV | 11 | 180 с | **90 с** |
| GRID | 1 | 30 с | **30 с** |
| ENERGY | 6 | 90 с | **60 с** |
| Все 18 | 18 | 270 с | **150 с** |

SOC (184) читается в каждом цикле **до** extended-заданий и не блокируется ими; `read()` удерживает `cycle_lock`, поэтому параллельных циклов нет; `next_jobs()` round-robin не накапливает задания; при timeout extended-значения не создаются, а hub публикует `stale` через `connection_ok=False`; `carried_over` и `last_updated` сохраняют возраст каждого поля. Всё это покрыто новыми тестами.

## 4. Feature flags и activation checklist

Подтверждено тестами: все четыре флага по умолчанию выключены; master flag `SUNLINK_STAGE64_EXTENDED` включает только 18 безопасных адресов из `production_allowed_registers()` и не включает 90/91/169/175/178/189/190/191/194/248/256/268/312/0x2730; включение одной группы не активирует остальные; LOAD-группа пуста; `attach_more_jobs()` не дублирует задания при повторном вызове.

Чек-лист (полный вариант в `services/stage66_validation.py`):

1. Подтвердить прошивку и шильдик AM3.
2. Получить разрешение владельца на FC03 read-back и сверку с HMI.
3. Убедиться, что второго master/poller нет.
4. Включить **только одну** группу, остальные оставить OFF.
5. Следить за `last_success`, `last_error`, `stale_fields`, `carried_over`.
6. Сверить единицы и знак с display инвертора.
7. Подготовить rollback: выключить флаг под контролем владельца.
8. Никогда не включать TOU, BMS, battery-module и 52 R/W в этом этапе.

## 5. Изменённые файлы

1. `server/services/deye_polling_service.py` — `attach_more_jobs(..., jobs_per_cycle=4)`
2. `server/services/stage66_validation.py` — новый: решения по конфликтам, timing, checklist
3. `server/tests/test_stage66_validation.py` — новый, 13 тестов
4. `app/src/test/java/com/sunlink/svitgrid/integration/Stage66ValidationAndroidTest.kt` — новый, 5 тестов
5. `docs/stages/stage66-telemetry-validation.md` — этот отчёт

Новые параметры в каталог не добавлены: единственное новое доказательство (F) разрешает декодирование, но не фактическую availability через Ebyte и не меняет confidence существующих записей.

## 6. Тесты

Backend: `python3 -m unittest discover -s tests -p 'test_*.py'` — **460/460 PASS** (было 447/447; +13 Stage 66).

Android: `./gradlew testDebugUnitTest --offline` — **305/305 PASS** (было 300/300 в Stage 65; +5 новых Stage 66). Paparazzi-эталоны не менялись. Первый прогон выявил ту же опечатку в новом тесте (`loadPower` вместо `pLoad`); исправлено, повторный прогон зелёный.

## 7. Безопасность

- Ни одного FC06/FC16, write-вызова или реального Modbus-опроса.
- Второй poller/client/процесс не создан; активная карта `{184}` сохранена; все флаги выключены.
- Production backend, `.env`, SQLite, gateway, Ebyte, инвертор, MikroTik/firewall/NAT/DNS/TLS не изменялись.
- `мобильное приложение.txt` сохранён.
- APK и GitHub Release не публиковались; Stage 67 не начинался.

Commit Stage 66 создаётся после отчёта; hash сообщается в финальном ответе.
