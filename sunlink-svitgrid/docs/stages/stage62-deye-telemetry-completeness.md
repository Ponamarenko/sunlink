# Stage 62 — Deye Telemetry Completeness & Register Map Verification

Дата: 2026-11-29. База: `250e2930c49040b133f67798098b12bfc6cc0b59` (Stage 61).
Канонический каталог: `stage62-parameter-catalog.json` (97 KB JSON, 111 записей, `schema_version=1`).

## 1. Executive Summary

- В репозитории и публичных источниках **нет официальной Modbus-карты для точной модели SUN-12K-SG02LP1-EU-AM3**. Официальное руководство подтверждает модель, 3 MPPT, LV-батарею, RS485 и 6 TOU-периодов, но не содержит ни одного Modbus-адреса.
- Лучшие доступные карты — **семейства SG02LP1** (kbialek, MarkLabs, сообщество V118) и локальные карты проекта. Они дают 64 адреса в коде и ещё несколько документов-only полей TOU. Только **5 регистров физически подтверждены на нашей модели**: 183, 184, 186, 187, 188.
- По умолчанию опрашивается **только регистр 184 (battery_soc)**. Extended-разрешённые 23 адреса включаются отдельным флагом `SUNLINK_EXTENDED_POLLING=1` (в production не включался).
- Составлен каталог из **111 записей**: 67 адресных строк + 10 energy-алиасов на те же регистры + 34 поля без регистра (phantom/BMS/derived).
- Реально до Android доходит один параметр с живым production-значением — `battery_soc`. Остальные контрактно доступны, но в default-конфигурации `null`.
- TOU-раскладка документно разрешена в пользу `256–261=Power`, `268–273=SOC`, но применимость к конкретной прошивке AM3 **не подтверждена** → статус `CONFLICT`, любые WRITE-рекомендации заблокированы.
- Ни одного физического опроса, Modbus-записи, изменения production или APK/Release не выполнялось.

## 2. Исследованная модель

**Deye SUN-12K-SG02LP1-EU-AM3**: однофазный гибридный инвертор 12 кВт, 3 MPPT, LOW-VOLTAGE battery 40–60 В, 250 A, RS485/CAN, 6 time-of-use периодов. Подтверждено официальным product page и руководством пользователя (55 стр.). В lineage `AM3` относится к 10/12 кВт; 5/6/7.6/8 кВт — `AM2`. Документы, описывающие «SUN-12K-SG02LP1-EU-AM2», —family label/typo, а не отдельная официальная модель.

Карты других семей **не применяются** к AM3: SG01LP1 (нет PV3=188), SG03LP1, SG04LP1, SG05LP1, трёхфазные LV SG04LP3/SG05LP3 (500–683, SOC=588, TOU 146–177), HV SG01HP3/SG02HP3 (500+, другой масштаб).

## 3. Изученные источники и надёжность

| Источник | Что подтверждает | Ограничение | Уверенность для AM3 |
|---|---|---|---|
| Официальный product page (deyeinverter.com) | Модель, 12 кВт, 3 MPPT, LV battery, 6 TOU-периодов | Нет register map | **A** для модели, 0 для регистров |
| Официальное User Manual PDF `BManualSUN-5-12K-SG02LP1-EU-AM3...pdf` | Обложка с AM3, TOU UI (Time/Power/SOC или Voltage/Grid/Gen) | Modbus упоминается только для parallel wiring; адресов нет | **A** модель/UI, 0 регистры |
| `docs/modbus-register-map.md`, `DEYE_SG02LP1_MODBUS_VERIFICATION.md`, `docs/stages/stage-34-...`, `docs/research/third-party-...` | Локальные карты SG02LP1, TOU 248–279, конфликты 90/91/169/190 | Явно «не официальный документ»; физически подтверждён только 184 | family B / AM3 — нет A |
| kbialek `deye-inverter-mqtt` SG02LP1 docs (raw GitHub) | 183/184/190/191, 169×10, 250–255 time, 256–261 power, 262–267 voltage, 268–273 SOC, 274–279 enable | README: «compatibility not guaranteed»; SG02LP1 строка ведёт на 7.6/8K-AM2 | B |
| MarkLabs «Deye Modbus — Complete Register List» | SG02LP1: PV3=188, 169×10, 268=SOC1, TOU 248–279 | Community source, 4xxxx alias в XLSX → риск ±1 | B |
| «Deye Modbus RTU Protocol V118» (community PDF) | 248 bit0, 250–255 HHMM, 256–261 power 1 W, 262–267 voltage 0.01 V, 268–273 capacity/SOC 1 %, 274–279 enable bitmask; Register 107 → PDU 0x006B (0-based) | Generic multi-model doc, 2021-era, не Deye-издание | B (лучшее документное доказательство) |
| `harunmahfud/ha-solarbridge` PR #8 (2026-11-20) | Исправлен off-by-one в сторонней транскрипции TOU, ta same layout | Профиль для SG05LP1, не AM3; нет сравнения с HMI | B (corroboration) |
| `main-branch/deye_gateway.py`, `ARCHITECTURE.md` | Legacy write-концепции 230/232/233/248–258, `256=SOC` | Устаревший write-код,противоречит всем независимым картам | C (outlier) |
| `мобильное приложение.txt` §9 | Политика: UI-only управление, Modbus write запрещён | Не register map | авторитетная политика |
| Локальные SQLite/фикстуры/тесты | История 9 stage-7 имён + `pv_total_power`, демо-сценарии | DEMO ≠ реальные измерения | A для факта наличия данных |

Библиография (URL): https://www.deyeinverter.com/product/hybrid-inverter-1/sun7-6-8-10-12ksg02lp1euam2-am3-7-612kw-single-phase-2-mppt-hybrid-inverter-lv-battery-supported.html ; https://hqcdn.hqsmartcloud.com/deyeinverter/2026/05/19/BManualSUN-5-12K-SG02LP1-EU-AM320260519en.pdf ; https://raw.githubusercontent.com/kbialek/deye-inverter-mqtt/main/docs/metric_group_deye_sg02lp1.md ; https://raw.githubusercontent.com/kbialek/deye-inverter-mqtt/main/docs/metric_group_deye_sg02lp1_timeofuse.md ; https://raw.githubusercontent.com/kbialek/deye-inverter-mqtt/main/src/deye_modbus.py ; https://marklabs.pl/en/deye-modbus-complete-register-list/ ; https://github.com/user-attachments/files/16597960/Deye.Modbus.protocol.V118.pdf ; https://github.com/harunmahfud/ha-solarbridge/pull/8 ; https://github.com/ioBroker/modbus-templates/issues/81 ; https://github.com/kellerza/sunsynk/blob/main/src/sunsynk/definitions/single_phase.py

## 4. Канонический каталог параметров

Файл: `sunlink-svitgrid/docs/stages/stage62-parameter-catalog.json`. Единственный источник истины для Stage 62; отчёт ссылается на него, а не дублирует определения. Структура: `schema_version`, `canonical`, `model`, `generated`, `addressing_convention` (PDU 0-based, не 4xxxx), `confidence_levels`, `parameters[]`. Каждая запись содержит все обязательные поля из ТЗ п.5 плюс `offset`, `aliases`, `ws_status`.

Итого **111 записей**. Распределение по confidence:

| confidence | количество | значение |
|---|---:|---|
| `CONFIRMED_MODEL` | 5 | 183, 184, 186, 187, 188 — физически прочитаны на AM3 |
| `CONFIRMED_FAMILY` | 29 | семейство SG02LP1, для AM3 прямо не подтверждено |
| `INDEPENDENT_SOURCE` | 16 | независимый источник, применимость к AM3 неизвестна |
| `CODE_ONLY` | 9 | только код/legacy-карта |
| `INFERRED` | 1 | расчётное `pv.total_power` |
| `CONFLICT` | 18 | источники противоречат друг другу |
| `UNKNOWN` | 33 | phantom-поля, BMS и поля без producer |

По категориям: BMS 5, Battery 13, Energy 11, Error 3, Grid 21, Inverter 13, Load 13, Other 11, PV 15, Status 4, Temperature 2.
По polling: Active 1 (184), Extended (flag off) 30 (22 уникальных адреса + 8 energy-алиасов), Candidate only 3 (90, 91, 190), Not polled 77.
По REST: Available 1, Partially available 49, Not available 61. По WS: Available 43 (35 каталожных ключей + 8 алиасов), Not available 68. По Android: Displayed 33, Model only 45, Not implemented 33.

## 5. Полная матрица покрытия Register → Android

`Snapshot = да` означает, что поле попадает в `TelemetrySnapshot`/full-модель (в default-конфигурации значение может быть `null`).

| id | addr | confidence | Poller | Snapshot | REST | WS | Android |
|---|---:|---|---|---|---|---|---|
| `battery.daily_charge_energy` | 70 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `battery.daily_discharge_energy` | 71 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `battery.total_charge_energy` | 72 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `battery.total_charge_energy_high` | 73 | CONFIRMED_FAMILY | Not polled | нет | Not available | Not available | Not implemented |
| `battery.total_discharge_energy` | 74 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `battery.total_discharge_energy_high` | 75 | CONFIRMED_FAMILY | Not polled | нет | Not available | Not available | Not implemented |
| `battery.temperature` | 182 | CONFLICT | Not polled | нет | Partially available | Available | Displayed |
| `battery.voltage` | 183 | CONFIRMED_MODEL | Extended (flag off) | да | Partially available | Available | Displayed |
| `battery.soc` | 184 | CONFIRMED_MODEL | Active | да | Available | Available | Displayed |
| `battery.status` | 189 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Available | Model only |
| `battery.power` | 190 | CONFLICT | Candidate only | да | Partially available | Available | Displayed |
| `battery.current` | 191 | CONFLICT | Extended (flag off) | да | Partially available | Available | Displayed |
| `battery.voltage_legacy_185` | 185 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `pv.total_energy_legacy_60` | 60 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `pv.daily_energy_legacy_63` | 63 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `pv.total_energy` | 96 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `pv.total_energy_high` | 97 | CONFIRMED_FAMILY | Not polled | нет | Not available | Not available | Not implemented |
| `pv.daily_energy` | 108 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv1_voltage` | 109 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv1_current` | 110 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv2_voltage` | 111 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv2_current` | 112 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv3_voltage` | 113 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv3_current` | 114 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv1_power` | 186 | CONFIRMED_MODEL | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv2_power` | 187 | CONFIRMED_MODEL | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.pv3_power` | 188 | CONFIRMED_MODEL | Extended (flag off) | да | Partially available | Available | Displayed |
| `pv.total_power` | — | INFERRED | Not polled | да | Partially available | Not available | Displayed |
| `grid.daily_import_energy` | 76 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `grid.daily_export_energy` | 77 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `grid.total_import_energy` | 78 | CONFLICT | Not polled | нет | Partially available | Not available | Model only |
| `grid.total_import_energy_high` | 80 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `grid.total_export_energy` | 81 | CONFIRMED_FAMILY | Not polled | нет | Partially available | Not available | Model only |
| `grid.total_export_energy_high` | 82 | CONFIRMED_FAMILY | Not polled | нет | Not available | Not available | Not implemented |
| `grid.voltage_l1` | 150 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `grid.voltage_l2` | 151 | CONFLICT | Not polled | нет | Partially available | Available | Model only |
| `grid.current_l1` | 164 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Available | Displayed |
| `grid.current_l2` | 165 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Available | Model only |
| `inverter.micro_power` | 166 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `grid.internal_ct_l1_power` | 167 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Not available | Model only |
| `grid.internal_ct_l2_power` | 168 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Not available | Model only |
| `grid.power` | 169 | CONFLICT | Not polled | да | Partially available | Available | Displayed |
| `grid.external_ct_l1_power` | 170 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Not available | Model only |
| `grid.external_ct_l2_power` | 171 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Not available | Model only |
| `grid.ct_power_legacy` | 172 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `grid.frequency` | 192 | CONFLICT | Extended (flag off) | да | Partially available | Available | Displayed |
| `grid.connected` | 194 | INDEPENDENT_SOURCE | Not polled | нет | Partially available | Available | Model only |
| `inverter.l1_power` | 173 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `inverter.l2_power` | 174 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `load.power` | 175 | CONFLICT | Extended (flag off) | да | Partially available | Available | Displayed |
| `load.l1_power_legacy` | 176 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `load.daily_energy_legacy` | 84 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `load.total_energy_legacy` | 85 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `inverter.dc_temperature` | 90 | CONFLICT | Candidate only | да | Partially available | Available | Displayed |
| `inverter.ac_temperature` | 91 | CONFLICT | Candidate only | да | Partially available | Available | Displayed |
| `inverter.fault_code_1` | 103 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `inverter.fault_code_2` | 104 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `config.max_solar_power_limit` | 230 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `config.max_charge_current` | 232 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `config.max_discharge_current` | 233 | CODE_ONLY | Not polled | нет | Not available | Not available | Not implemented |
| `tou.global_enable` | 248 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `tou.time_1` | 250 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `tou.power_1_or_soc_legacy` | 256 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `tou.power_2_or_legacy` | 257 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `tou.power_3_or_grid_charge_legacy` | 258 | CONFLICT | Not polled | нет | Not available | Not available | Not implemented |
| `tou.voltage_1` | 262 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `tou.soc_1` | 268 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `tou.enable_1` | 274 | INDEPENDENT_SOURCE | Not polled | нет | Not available | Not available | Not implemented |
| `pv.status` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `grid.import_power` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `grid.export_power` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `load.voltage` | — | UNKNOWN | Not polled | нет | Not available | Available | Model only |
| `load.current` | — | UNKNOWN | Not polled | нет | Not available | Available | Model only |
| `load.frequency` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `load.power_factor` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `load.energy` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `load.total_energy` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `load.status` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `energy.daily_consumption` | — | UNKNOWN | Not polled | нет | Not available | Not available | Displayed |
| `inverter.dc_voltage` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.ac_voltage` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.ac_current` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.ac_frequency` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.active_power` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.reactive_power` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.apparent_power` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.power_factor` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.operating_state` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.fault_code` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.warning_code` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.communication_status` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `inverter.efficiency` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `warnings.battery` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `errors.modbus` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `system.last_poll` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `system.active_registers` | — | UNKNOWN | Not polled | нет | Not available | Not available | Model only |
| `energy.daily_pv` | 108 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `energy.total_pv` | 96 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `energy.daily_grid_import` | 76 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `energy.daily_grid_export` | 77 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `energy.total_grid_import` | 78 | CONFLICT | Not polled | нет | Partially available | Not available | Model only |
| `energy.total_grid_export` | 81 | CONFIRMED_FAMILY | Not polled | нет | Partially available | Not available | Model only |
| `energy.daily_battery_charge` | 70 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `energy.daily_battery_discharge` | 71 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Displayed |
| `energy.total_battery_charge` | 72 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `energy.total_battery_discharge` | 74 | CONFIRMED_FAMILY | Extended (flag off) | да | Partially available | Available | Model only |
| `bms.connection` | — | UNKNOWN | Not polled | нет | Not available | Not available | Not implemented |
| `bms.type` | — | UNKNOWN | Not polled | нет | Not available | Not available | Not implemented |
| `bms.soc` | — | UNKNOWN | Not polled | нет | Not available | Not available | Not implemented |
| `bms.voltage` | — | UNKNOWN | Not polled | нет | Not available | Not available | Not implemented |
| `bms.charge_discharge_limits` | — | UNKNOWN | Not polled | нет | Not available | Not available | Not implemented |

## 6. Разбивка по категориям

- **PV (15):** 96/97 total energy, 108 daily, 109–114 PV1–3 V/A, 186–188 PV1–3 power (физически подтверждены), `pv.total_power` (derived), legacy 60/63. 3 MPPT корректны именно для 12K; на 7.6/8K PV3 отсутствует.
- **Battery (13):** 70/71 daily charge/discharge, 72–75 totals, 182 temperature (CONFLICT), 183/184 (CONFIRMED_MODEL), 189 status, 190 power (CONFLICT), 191 current, legacy 185.
- **BMS (5):** connection/type/SOC/voltage/limits — **ни одного адреса** ни в одной карте. BMS-протокол battery-side не проброшен через этот Modbus-порт.
- **Grid (21):** 76/77 daily import/export, 78–82 totals, 150/151 voltage L1/L2, 164/165 current, 166/167/168/169/170/171/172 power/CT (много конфликтов), 192 frequency, 194 connected.
- **Load (13):** 173/174 phase power, 175 load power, legacy 176/84/85, плюс phantom-поля full-модели. Настоящего daily/total load energy в доступной register map нет.
- **Inverter (13):** 90/91 temperatures (CONFLICT offset), 103/104 fault codes (UNKNOWN format), 13 phantom-полей `inverter.*` без producer.
- **Energy (11):** 10 алиасов на реальные счётчики PV/Grid/Battery + phantom `energy.daily_consumption`.
- **Temperature (2):** 90/91 (дублируются в Inverter-категории каталога как отдельные записи с CONFLICT).
- **Status (4):** `pv.status`, `warnings.battery`, `system.last_poll`, `system.active_registers` — phantom.
- **Error (3):** `inverter.fault_code_1/2` (103/104, INDEPENDENT_SOURCE) и `errors.modbus` (phantom).
- **Other (11):** WRITE-концепции 230/232/233 и TOU 248–274, все с implementation_status `Not implemented`.

## 7. Параметры, которые уже доступны

- **С живым значением в default production:** только `battery_soc` (184) — `battery.soc`, `batt_soc`, WS `battery_soc`, Home/Battery/Diagnostics/AllParameters.
- **Контрактно доступны (REST full/flat/WS), но `null` без extended polling:** 183, 191, 70–77, 96, 108, 109–114, 150, 175, 186–188, 192 и их category-алиасы.
- **История:** в локальной БД есть выборки только для 9 stage-7 имён и `pv_total_power` (`history_service.KNOWN_PARAMETERS`); `pv_total_power` пишется только при полном наборе трёх PV.

## 8. Параметры, известные, но не опрашиваемые

- Extended-allowlist (23 адреса, флаг выключен): 70,71,72,74,76,77,96,108,109–114,150,175,183,184,186–188,191,192. При включении задания выполняются по 4 за цикл → ~3 минуты на параметр при 30-секундном цикле, не «реальное время».
- Кандидаты: 90, 91, 190 — присутствуют в DEMO/mock и `CANDIDATE_REGISTERS`, но не в extended allowlist.
- Не разрешены вовсе: 73,75,78,80,81,82,97,151,164–172,173,174,182,189,194,103,104 и весь TOU-блок.

## 9. Параметры, которые опрашиваются, но теряются

1. `pv.total_power` / `p_sun` — вычисляются в REST flat и в full, но **не добавляются в `snapshot.values`**, поэтому отсутствуют в WS; Android `WebSocketTelemetryMapper` читает несуществующий ключ `p_sun`.
2. `total_pv_energy_low` — Android WS-маппер запрашивает `total_pv_energy`, ключа нет в каталоге.
3. `grid_power` (169) — REST `_flat_live` жёстко пишет `p_grid=null`, `LiveRawDto` не имеет поля `grid_power`; данные теряются даже если регистр прочитан диагностическим адаптером.
4. `load_power` (175) — legacy `p_load` жёстко null; Android компенсирует fallback'ом на `load_power`.
5. Расширенные значения переносятся между циклами (`self._extended_values`) при 4 заданиях на цикл: старые value timestamp сохраняются корректно, но envelope timestamp/sequence обновляются — downstream выглядит как свежее чтение.
6. `pv_total_power` в истории и `pv.total_power` в full используют timestamp снимка, а не timestamp последнего PV-измерения.

## 10. Параметры, которые не удалось подтвердить

- Точная применимость **любой** independent-карты к прошивке AM3 (нет официального register map и нет разрешённого FC03 read-back).
- Масштаб/знак `battery_power` (190): ×1 baseline vs ×0.1 candidate; знак заряд/разряд локально и в Sunsynk противоположен.
- Offset температур 90/91: −100 в `register_metadata.py`, 0 в `extended_register_map.py`.
- Масштаб `grid_power` (169): ×10 SG02LP1 vs ×1 SG01LP1; знак импорт/экспорт.
- Signedness 186–188 и 175.
- Назначение 194 (`grid_connected`), value map 189, формат 103/104, тип 166, адрес high word 78→80.
- BMS-параметры и все phantom-поля `inverter.*`/`load.*`/`grid.*_power` — нет producer'ов.
- 230/232/233 и TOU-адреса — только legacy write-концепции.

## 11. Все найденные конфликты register maps

| Адрес | Конфликт | Статус |
|---:|---|---|
| 60, 63, 84, 85 | legacy DWORD-счётчики отклонены текущей картой; реальные 96/108/76/77 | CODE_ONLY |
| 72/74 | legacy `daily_buy_energy` vs `total_battery_charge/discharge` | CONFLICT |
| 78/80 | high word 80 vs legacy 79 | CONFLICT |
| 90/91 | offset −100 vs 0; DEMO history считает `+offset` (236.5 °C вместо 36.5) | CONFLICT |
| 96/108 | legacy total/daily PV на 60/63 вместо 96/108 | CODE_ONLY |
| 151 | L2 voltage (0.1 V) vs legacy frequency (0.01 Hz) | CONFLICT |
| 166 | U_WORD micro_inverter_power vs S_WORD grid_inverter_power | CONFLICT |
| 169 | ×10 SG02LP1 vs ×1 SG01LP1; знак | CONFLICT |
| 172 | grid CT в legacy, отсутствует в extended; 167 ≠ 169 ≠ 172 | INDEPENDENT_SOURCE |
| 175 | S_WORD (extended) vs U_WORD (legacy) | CONFLICT |
| 182 | battery_temperature исключён адаптером; историческое 222 °C | CONFLICT |
| 183/191 | `production_allowed` и confidence различаются между картами; legacy scale 0.1 для 191 | CONFLICT |
| 185 | legacy battery voltage вместо подтверждённого 183 | CODE_ONLY |
| 186–188 | S_WORD vs U_WORD при физически подтверждённых значениях | CONFIRMED_MODEL + заметка о конфликте |
| 190 | ×1 vs ×0.1; знак заряд/разряд | CONFLICT |
| 192 | grid_frequency 0.01 Hz vs legacy inverter_temp | CONFLICT |
| docstring | `extended_register_map.py:5-7` и `extended_polling.py:4-6` утверждают «только 184», хотя `production_allowed=True` у 23 адресов | documentation drift |
| `deye_readonly_adapter.py` | собственный дублирующий REGISTER_MAP (23 адреса), отличный от-domain карт | diagnostic-only |

## 12. Отдельный разбор TOU 248–279

Все найденные упоминания: legacy `main-branch/deye_gateway.py:111–117` и `ARCHITECTURE.md` (`248 enable`, `250 time_1`, `256 soc_1`, `257 power_1`, `258 grid_charge_1`), локальный `docs/modbus-register-map.md:43–44,68–70`, kbialek SG02LP1 timeofuse, MarkLabs, V118 pp.21–24, ha-solarbridge PR #8, stage 5/6 Sunsynk profile.

Сравнение раскладки:

| Диапазон | Legacy | Независимые источники / V118 |
|---|---|---|
| 248 | 0/1 enable | bit0 on/off, bits1–7 weekdays, bit8 work mode |
| 250–255 | time 1 (и остальные слоты) | HHMM time 1–6 — **совпадение** |
| 256 | **SOC 1** | **Power 1**, 1 W |
| 257 | Power 1 | Power 2 |
| 258 | grid charge 1 | Power 3 |
| 262–267 | absent | Voltage 1–6, 0.01 V |
| 268–273 | absent | **SOC/capacity 1–6**, 1 % |
| 274–279 | absent | Enable 1–6 bitmask (grid/gen/GM/BU/CH) |

Проверка zero/one-based: В V118 пример register 107 → PDU `0x006B`; kbialek вставляет `first_reg` напрямую в PDU; legacy `write_register(256)` тоже передаёт 0-based адрес. Сдвиг ±1 дал бы PDU 255 = Time 6, **не SOC** — расхождение не является ошибкой нумерации.

Вывод: раскладка документно разрешена в пользу независимой карты; legacy `256=SOC` — внутренне непоследовательный outlier. Но **применимость к конкретной прошивке AM3 не подтверждена**: нет официальной карты, V118 generic 2021, kbialek предупреждает о несовместимости, применимости к 12K-AM3 нет, HMI-сверки не проводилось. Итоговый confidence: `CONFLICT` для 248/250/256/257/258, `INDEPENDENT_SOURCE` для 262/268/274. Любые FC06/FC16 и публикация TOU как подтверждённых настроек **заблокированы**.

## 13. Ошибки декодирования и единиц

- `demo_backend.py:69` складывает `+offset` там, где `normalizer.py:113` вычитает: DEMO-история температур показывает 236.5 °C вместо 36.5 °C.
- `REGISTER_MAP` для 90/91 имеет `offset=100`, `EXTENDED_REGISTERS` — `offset=0`: 1410 raw → 41 °C vs 141 °C.
- `battery_power` 190 candidate ×0.1: DEMO raw 1915 → 1915 W, хотя V×I ≈ 192 W;Отрицательный raw 0xF8C3 → −1853 W вместо −185.3 W.
- `battery_current` 191: legacy scale 0.1 vs 0.01.
- `grid_power` 169 ×10 vs ×1; `grid_voltage_l2` 151 не является частотой.
- Energy-vs-power: `grid.import_power/export_power` и `load.energy` — phantom; реальные `daily_grid_import/export` в kWh. `AnalyticsScreen.sumPresent` суммирует суточные счётчики по бакетам, умножая суточную величину на число бакетов.
- Знак: `InverterData.pGrid > 0 = export`, `TelemetryHelpers.gridFlowDirection > 1 = import` — прямое противоречие; знак батареи в legacy UI «заряд» против redesign `UNKNOWN`.
- Дублирование имён: SOC (`battery_soc`/`batt_soc`/`battery.soc`), PV (`p_string*`/`pvN_*`/`p_sun`/`pv.total_power`), fault (`fault_code_1`/`inverter_fault_code`/`errors.inverter`).
- `available_registers` = число известных метаданных (9), а не число живых измерений.

## 14. Что можно добавить в приложение без изменения production-опроса

Уже есть в контракте и парсится Android (но в default-конфигурации будет `null`, пока source не отдаст значение):

- PV: `pv1/2/3_power`, `pv1/2/3_voltage`, `pv1/2/3_current`, `pv.daily_energy`, `pv.total_energy`, `pv.total_power`.
- Battery: `battery.voltage/current/power/temperature`, `battery.daily_charge_energy`, `battery.daily_discharge_energy`, `battery.total_charge_energy`, `battery.total_discharge_energy`, `battery.status`.
- Grid: `grid.voltage_l1/l2`, `grid.current_l1/l2`, `grid.frequency`, `grid.power`, `grid.import_energy`, `grid.export_energy`, `grid.connected`, CT powers, total energies.
- Load: `load.power`, `load.voltage`, `load.current`, `load.energy`.
- Inverter/Status: `inverter.dc_temperature`, `inverter.ac_temperature` и все phantom `inverter.*`, `status.*`, `warnings.*`, `errors.*`, `system.*`.
- История: 9 stage-7 параметров + `pv_total_power` (согласно существующей схеме БД).

Исправления без polling: WS-ключ `total_pv_energy_low`, пересчёт `pv.total_power`/`p_sun` в WS-пути, REST `p_grid`, конфликт знака сети, ×10 в DEMO-фикстурах батареи. **В Stage 62 эти исправления не применялись** (этап исследования).

## 15. Что потребует отдельного согласования на расширение опроса

1. 23 `production_allowed` адреса extended-карты —— в них флаг `SUNLINK_EXTENDED_POLLING=1` меняет состав production-опроса.
2. Кандидаты 90, 91, 190 — после разрешения конфликтов offset/scale/sign.
3. Не разрешённые картой адреса: 73,75,78,80,81,82,97,151,164–172,173,174,182,189,194,103,104.
4. Весь TOU-блок 248–279 — только после верификации карты на конкретной прошивке AM3 и явного разрешения владельца.
5. BMS-параметры и phantom-поля — требуется новый источник данных/протокол, не существует в текущем Modbus-контракте.
6. Любая FC06/FC16/write — отдельное согласование, аудит и rollback (Stage 65/66).

## 16. Рекомендации для последующих этапов

- Stage 63: фильтровать stale/quality в `/api/stats/summary`, убрать дубли алиасов из `/api/telemetry/quality`, исправить `active_registers`, агрегировать энергию из power, а не суммировать суточные счётчики.
- Stage 64: устранить WS-потери (п.14), добавить недостающие `InverterData` поля, отображать unit/confidence/verification и честно показывать `null`.
- Stage 65: TOU и write-архитектура — только после верификации 248–279; никаких старых write-endpoints.
- Stage 62+ (после согласования): расширение polling по одному parameters с read-back и сверкой с HMI.

## 17. Изменённые файлы

1. `docs/stages/stage62-parameter-catalog.json` — **новый**, канонический каталог (111 записей).
2. `docs/stages/stage62-deye-telemetry-completeness.md` — этот отчёт.
3. `sunlink-svitgrid/server/tests/test_stage62_telemetry_catalog.py` — **новый**, 16 тестов.

Production backend, `.env`, SQLite, gateway, poller, interval, Android, APK и Release не изменялись.

## 18. Результаты тестирования

Команда: `python3 -m unittest discover -s tests -p 'test_*.py'` из `sunlink-svitgrid/server`: **416/416 PASS** (400 после Stage 61 + 16 новых Stage 62).

Новые тесты подтверждают: схему каталога (111 записей, уникальные id, все обязательные поля), точные счётчики confidence и категорий, что `CONFIRMED_MODEL` = только 183/184/186/187/188, что phantom-поля не имеют адреса, что TOU/WIRE-записи не реализованы, совпадение allowlist каталога с кодом (`{184}` active + 22 extended), 43 WS-доступных записи и потерю `pv.total_power` в WS, signed/unsigned 16-bit, 32-bit LW_HW и разницу word order, candidate scale/offset (190 → 191.5 Вт, 90 → 41 °C), отказ от zero при `None`/неверных словах/невалидных диапазонах, отклонение SOC 6634, корректные единицы W/kWh/Hz/%. Android-код не менялся, поэтому повторная сборка Android не выполнялась; зафиксирован результат Stage 61 — 283/283 unit-теста PASS.

## 19. Подтверждение ограничений безопасности

- Ни одного FC06/FC16 или иной Modbus-записи не выполнено.
- Дополнительных Modbus-опросов физического инвертора не было; все проверки — на mock/fixtures и чистых функциях декодера.
- Второй master/client/poller не создавался; интервал и состав опроса не менялись.
- Production backend, `.env`, SQLite, gateway, poller, инвертор, Ebyte, MikroTik, firewall, NAT, DNS, TLS не изменялись и не перезапускались.
- APK и GitHub Release не публиковались.
- Пользовательский untracked-файл `мобильное приложение.txt` сохранён.
- Stage 63–66 не начинались; требуется отдельное согласование.

Commit Stage 62 создан в `main` после отчёта; фактический hash сообщается в финальном ответе (`git log -1 --grep='Stage 62'`).
