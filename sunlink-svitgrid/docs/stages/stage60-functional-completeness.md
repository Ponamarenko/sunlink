# Stage 60 — функциональная полнота SunLink

Дата: 2026-11-29. Ветка `main`, база `ab33baea7e56081989c274c71cbf27b057f88335`.

## 1. Цель и границы

Цель: инвентаризировать **все реальные** поля Deye, доступные через production API, проверить, что Android показывает каждое доступное поле, подготовить безопасную архитектуру управления и зафиксировать пробелы backend.

Границы соблюдены:

- Production `192.168.25.20` / `sunlink.pp.ua:9443` читался **только на чтение**.
- Не менялись backend, `.env`, SQLite, `deye_gateway.py`, poller, сервисы, register map, Ebyte, MikroTik, firewall, NAT, DNS, TLS; ничего не деплоилось.
- Не выполнялись Modbus-записи (FC06/FC16), не создавался второй master/poller, физических экспериментов не было.
- Нет демо-телеметрии: отсутствующее значение остаётся `null` и отображается как «—».
- Сохранены `MainViewModel`/`DataRepository`, REST/WS, DTO, навигация, украинская локализация, тёмная Hybrid Premium UI.
- APK и GitHub Release **не публиковались**.

Версия осталась `2.58.0` / versionCode `83`.

## 2. Метод и источники

- Живой production API: `/api/telemetry/full`, `/api/telemetry/quality`, `/api/telemetry/catalog`, `/api/live/raw` (только GET).
- Код: `sunlink-svitgrid/server/deye_gateway.py`, `domain/telemetry.py`, `domain/extended_register_map.py`, `domain/register_metadata.py`, `services/history_service.py`, `services/telemetry_catalog.py`, `services/extended_polling.py`.
- Android: `data/dto/*`, `data/model/InverterData.kt`, `data/map/WsToFullFieldMap.kt`, `data/repository/DataRepository.kt`, `viewmodel/MainViewModel.kt`, `ui/redesign/*`.
- Старый `main-branch/deye_gateway.py` использован только как источник **концепций управления**; production-сервер write-эндпоинтов не содержит.

Факт production-конфигурации: по умолчанию active poll = только `{184: battery_soc}`; extended polling (23 `production_allowed` адресов) включается отдельно. В момент аудита после включения extended заполнена часть полей categories; значительное число слотов остаётся `null`.

## 3. Каталог параметров (49 из `/api/telemetry/catalog`)

`prod` = `production_allowed`. `full-поля` — целевые ключи категориальной модели. «Экраны» перечислены по прямым обращениям к ключу; **AllParametersScreen** дополнительно отображает все поля `full.categories` динамически, включая `null`.

| api_name | addr | confidence | prod | full-поля | экран(ы) |
|---|---:|---|---|---|---|
| `daily_battery_charge` | 70 | MODEL_COMPATIBLE | да | battery.daily_charge_energy | AnalyticsScreen, BatteryScreen, EnergyScreen, HomeScreen |
| `daily_battery_discharge` | 71 | MODEL_COMPATIBLE | да | battery.daily_discharge_energy | AnalyticsScreen, BatteryScreen, EnergyScreen, HomeScreen |
| `total_battery_charge_low` | 72 | MODEL_COMPATIBLE | да | battery.total_charge_energy | AllParametersScreen |
| `total_battery_charge_high` | 73 | MODEL_COMPATIBLE | нет | — | — |
| `total_battery_discharge_low` | 74 | MODEL_COMPATIBLE | да | battery.total_discharge_energy | AllParametersScreen |
| `total_battery_discharge_high` | 75 | MODEL_COMPATIBLE | нет | — | — |
| `daily_grid_import` | 76 | MODEL_COMPATIBLE | да | grid.import_energy, energy.daily_grid_import | DiagnosticsScreen, EnergyScreen, GridScreen, HomeScreen |
| `daily_grid_export` | 77 | MODEL_COMPATIBLE | да | grid.export_energy, energy.daily_grid_export | DiagnosticsScreen, EnergyScreen, GridScreen, HomeScreen |
| `total_grid_import_low` | 78 | MODEL_COMPATIBLE | нет | — | — |
| `total_grid_import_high` | 80 | MODEL_COMPATIBLE | нет | — | — |
| `total_grid_export_low` | 81 | MODEL_COMPATIBLE | нет | — | — |
| `total_grid_export_high` | 82 | MODEL_COMPATIBLE | нет | — | — |
| `dc_temperature` | 90 | MODEL_COMPATIBLE | нет | inverter.dc_temperature | AllParametersScreen |
| `ac_temperature` | 91 | MODEL_COMPATIBLE | нет | inverter.ac_temperature | AllParametersScreen |
| `total_pv_energy_low` | 96 | MODEL_COMPATIBLE | да | pv.total_energy, energy.total_generation | AllParametersScreen |
| `total_pv_energy_high` | 97 | MODEL_COMPATIBLE | нет | — | — |
| `fault_code_1` | 103 | UNKNOWN | нет | — | — |
| `fault_code_2` | 104 | UNKNOWN | нет | — | — |
| `daily_pv_energy` | 108 | MODEL_COMPATIBLE | да | pv.daily_energy, energy.daily_generation | AnalyticsScreen, EnergyScreen, HomeScreen, SolarScreen |
| `pv1_voltage` | 109 | MODEL_COMPATIBLE | да | pv.pv1_voltage | SolarScreen, AllParametersScreen |
| `pv1_current` | 110 | MODEL_COMPATIBLE | да | pv.pv1_current | SolarScreen, AllParametersScreen |
| `pv2_voltage` | 111 | MODEL_COMPATIBLE | да | pv.pv2_voltage | SolarScreen, AllParametersScreen |
| `pv2_current` | 112 | MODEL_COMPATIBLE | да | pv.pv2_current | SolarScreen, AllParametersScreen |
| `pv3_voltage` | 113 | MODEL_COMPATIBLE | да | pv.pv3_voltage | SolarScreen, AllParametersScreen |
| `pv3_current` | 114 | MODEL_COMPATIBLE | да | pv.pv3_current | SolarScreen, AllParametersScreen |
| `grid_voltage_l1` | 150 | MODEL_COMPATIBLE | да | grid.voltage_l1 | GridScreen, HomeScreen, AllParametersScreen |
| `grid_voltage_l2` | 151 | MODEL_COMPATIBLE | нет | grid.voltage_l2 | AllParametersScreen |
| `grid_current_l1` | 164 | MODEL_COMPATIBLE | нет | grid.current_l1 | GridScreen, AllParametersScreen |
| `grid_current_l2` | 165 | MODEL_COMPATIBLE | нет | grid.current_l2 | AllParametersScreen |
| `micro_inverter_power` | 166 | MODEL_COMPATIBLE | нет | — | — |
| `internal_ct_l1_power` | 167 | MODEL_COMPATIBLE | нет | — | — |
| `internal_ct_l2_power` | 168 | MODEL_COMPATIBLE | нет | — | — |
| `grid_power` | 169 | MODEL_COMPATIBLE | нет | grid.power | DiagnosticsScreen, EnergyScreen, GridScreen, HomeScreen |
| `external_ct_l1_power` | 170 | MODEL_COMPATIBLE | нет | — | — |
| `external_ct_l2_power` | 171 | MODEL_COMPATIBLE | нет | — | — |
| `inverter_l1_power` | 173 | MODEL_COMPATIBLE | нет | — | — |
| `inverter_l2_power` | 174 | MODEL_COMPATIBLE | нет | — | — |
| `load_power` | 175 | MODEL_COMPATIBLE | да | load.power | DiagnosticsScreen, EnergyScreen, HomeScreen, LoadScreen |
| `battery_temperature` | 182 | MODEL_COMPATIBLE | нет | battery.temperature | BatteryScreen, DiagnosticsScreen |
| `battery_voltage` | 183 | PHYSICALLY_VERIFIED | да | battery.voltage | BatteryScreen, DiagnosticsScreen, EnergyScreen, HomeScreen |
| `battery_soc` | 184 | PHYSICALLY_VERIFIED | да | battery.soc | BatteryScreen, DiagnosticsScreen, HomeScreen |
| `pv1_power` | 186 | PHYSICALLY_VERIFIED | да | pv.pv1_power | DiagnosticsScreen, SolarScreen |
| `pv2_power` | 187 | PHYSICALLY_VERIFIED | да | pv.pv2_power | SolarScreen, AllParametersScreen |
| `pv3_power` | 188 | PHYSICALLY_VERIFIED | да | pv.pv3_power | SolarScreen, AllParametersScreen |
| `battery_status` | 189 | MODEL_COMPATIBLE | нет | battery.status, status.battery | AllParametersScreen |
| `battery_power` | 190 | MODEL_COMPATIBLE | нет | battery.power | BatteryScreen, HomeScreen |
| `battery_current` | 191 | MODEL_COMPATIBLE | да | battery.current | BatteryScreen, DiagnosticsScreen, EnergyScreen, HomeScreen |
| `grid_frequency` | 192 | MODEL_COMPATIBLE | да | grid.frequency | GridScreen, AllParametersScreen |
| `grid_connected` | 194 | MODEL_COMPATIBLE | нет | grid.connected, status.grid | AllParametersScreen |

Итог каталога: 49 описаний, 23 `production_allowed`, 5 физически подтверждённых (183, 184, 186, 187, 188). Значения confirmed ≠ `model_compatible`.

## 4. REST/WS контракт

### 4.1 Endpoints production

| Method | Path | Назначение / формат |
|---|---|---|
| GET | `/api/telemetry/full` | `source, timestamp, connection_status, stale, inverter_id, categories`; 80 слотов в 10 категориях |
| GET | `/api/telemetry/quality` | `stale`, `known/available/unavailable_parameters`, `by_confidence`, `categories`, `active_registers`, `extended_polling` |
| GET | `/api/telemetry/catalog` | 49 item-ов с `address`, `unit`, `confidence`, `production_allowed`, `function_code` |
| GET | `/api/live/raw` | плоский SvitGrid-контракт: `p_sun`, `p_load`(всегда null), `p_batt`, `p_grid`(всегда null), `batt_soc`, `load_power`, PV/energy и т.д. |
| GET | `/api/history/series` | `parameter, period=24h\|7d\|30d`; points `{timestamp,value,gap,samples?}`, bucket-усреднение |
| GET | `/api/stats/summary` | `min/max/avg/sum/count` без фильтрации по quality/source |
| GET | `/api/measurements/latest`, `/api/measurements/history` | сырые Measurement с confidence/quality |
| GET | `/api/health`, `/api/version`, `/registers`, `/status`, `/api/inverters` | служебные; `/read` всегда 403 |
| GET | `/weather`, `/forecast` | Open-Meteo, Kyiv; погода — **не** телеметрия инвертора |
| WS | `/ws` | `live_data` каждые 5 с: `data` (плоский parameter→Measurement), `status`, `timestamp` |

### 4.2 Структура Measurement и расхождения

Measurement REST/WS: `raw_value, normalized_value, unit, confidence, quality, address, timestamp, verification`. `verification` в production сейчас всегда `null`; `pv.total_power` не имеет этого ключа (нестабильная схема).

Ключевые расхождения REST ↔ WS:

1. `/api/telemetry/full` — категории, `/ws` — плоские имена из каталога, `/api/live/raw` — третья форма. Один маппер их не объединял.
2. `stale` есть только в full/quality; в WS-кадре его нет.
3. Три разных timestamp (snapshot/send/now) для одного и того же значения.
4. `p_sun`/`pv.total_power` — частичная сумма PV, при этом history пишет `pv_total_power` только при полном наборе трёх PV.
5. `p_grid`/`p_load` в `/api/live/raw` захардкожены в `null`, хотя `load_power` (175) реально присутствует.
6. `error` цикла опроса не попадает ни в full, ни в WS, ни в status.
7. History хранит только средние по бакету, без min/max/confidence; `gap=true` + `null` работают корректно.
8. У `battery_soc` в production-истории есть невозможные выбросы (`6634.8`, `6511.2`) — Android фильтрует их через `isValidSoc()`/`sanitizedSocSeries()`, не подменяя нулями.

## 5. Покрытие Android до и после Stage 60

| Канал | До | После |
|---|---|---|
| REST full → `TelemetryFullDto.categories` | Все 10 категорий, 80 слотов | Без изменений, все слоты доступны |
| WS `live_data` → full | 30 ключей, из них 3 неверных (`total_pv_energy`, `grid_import_energy`, `grid_export_energy`) | 35 ключей по именам каталога → 41 target-поле, включая алиасы energy/status; неверные ключи исправлены |
| WS `live_data` → `InverterData` | Терялись частота, все энергии; `pLoad/pGrid` всегда null | Заполняются из реальных catalog-имён; отсутствующее остаётся null |
| `/api/live/raw` → `InverterData` | `inverterId` не заполнялся, `load_power` игнорировался | `inverterId` и `load_power` заполняются |
| `stale` в WS-режиме | `current?.stale ?: false` — навсегда false | Пересчитывается из `last_update` через единый `TelemetryFreshness` |
| `verification` | Поля нет в DTO | Добавлено в REST и WS DTO и копируется при merge |
| Экраны | `load.daily_energy`, `grid.daily_*_energy` — мёртвые ключи; «365d» без backend-периода; жёсткая заглушка сети | Ключи исправлены, «365d» убран, сеть показывает реальный `grid.power` |
| Confidence | `isConfirmed()` и `freshnessOf()` противоречили друг другу для `calculated`/`model_compatible` | Оставлено как есть: Diagnostics показывает технический provenance, UI-подписи дают human-readable статус; расхождение задокументировано как backend/UI gap |

Экраны: Home, Energy, Battery, Solar, Grid, Load, Analytics, Diagnostics, Inverter, All Parameters, More (навигация) — все читают **один** путь `MainViewModel.fullTelemetry`/`seriesByParam`; параллельного сетевого стека нет.

## 6. Отсутствующие параметры (не исправляются выдумыванием)

- Нет-producer слоты `full`: `load.voltage/current/frequency/power_factor/energy/total_energy/status`, `grid.import_power/export_power`, `pv.status`, `status.pv/load/inverter`, `warnings.*`, `errors.*`, `system.*`, почти все `inverter.*` (кроме температур). Их 30 из 80 — backend не имеет источников, Android честно показывает «—».
- `battery.power` (reg 190) не разрешён для production и имеет конфликт масштаба (×1 vs ×0.1), `grid.power` (169) тоже не разрешён → значения остаются null.
- `dc/ac_temperature` (90/91) не разрешены; формулы `-100` в `register_metadata.py` и без offset в `extended_register_map.py` расходятся.
- Прошивка/серийный номер инвертора API не отдаёт — строки остаются «Не передається».
- `/api/history/series` поддерживает только `24h/7d/30d` → период «Рік» удалён из Analytics rather than empty tab.
- Погоды как реального источника нет; production всегда `SUN`, не выводится из PV.

## 7. Исправления Android (Stage 60)

| Файл | Изменение |
|---|---|
| `data/map/WsToFullFieldMap.kt` | 36 реальных catalog-имён, алиасы `energy.*`/`status.*`, убраны несуществующие `grid_import_energy`/`grid_export_energy`/`total_pv_energy`; поддержка нескольких target-полей |
| `data/dto/LiveDataFullMapper.kt` | Перебор всех target-полей; `stale` из `last_update`, `inverter_id` из `status`, перенос `verification` |
| `data/dto/TelemetryFreshness.kt` (новый) | Единый разбор ISO-времени и порог 60 с для REST и WS |
| `data/dto/WebSocketDto.kt` | `verification`; `load_power/battery_power/grid_power`, частота, все суточные/накопительные энергии в `InverterData` |
| `data/dto/ComprehensiveDto.kt` | `verification` в `MeasurementValueDto` |
| `data/dto/ApiResponse.kt` | Реальное поле `load_power` из `/api/live/raw` |
| `data/repository/DataRepository.kt` | `inverterId` и приоритет `load_power` над всегда-null `p_load` |
| `viewmodel/MainViewModel.kt` | `isStale()` использует общий `TelemetryFreshness` |
| `ui/redesign/HomeScreen.kt`, `EnergyScreen.kt`, `LoadScreen.kt`, `AnalyticsScreen.kt` | Живые ключи `load.energy`, `grid.import_energy`, `grid.export_energy`; удалён «365d» |
| `ui/redesign/EnergyScreen.kt` | FlowsCard показывает реальный `grid.power` и направление импорт/экспорт вместо «Телеметрія недоступна» |
| `src/test/.../Stage60FunctionalCompletenessTest.kt` (новый) | 7 тестов контракта |
| `src/test/.../Stage54StitchImplementationTest.kt` | Ожидание «Рік» заменено на проверку отсутствия неподдерживаемого периода |

## 8. Пробелы backend (только документированы, НЕ применялись)

| Файл / функция | Проблема и риск |
|---|---|
| `deye_gateway.get_full_telemetry`, `get_telemetry_quality`, `websocket_endpoint` | Синхронный `read_all_registers()` внутри async-хендлеров → дополнительный блокирующий FC03 на каждый запрос и каждого WS-клиента каждые 5 с; event-loop блокируется, возникают `stale=True` ответы |
| `websocket_endpoint` | Один независимый poll loop на соединение, нет broadcast; утечка сокета при исключениях, кроме `WebSocketDisconnect` |
| `DeyePollingService._run_cycle` | Деградированный цикл с старыми `_extended_values` перемаркируется текущим `ts`; quality=`stale` строки попадают в history/stats без фильтра |
| `DeyeGateway.get_system_status` | Нет `stale`, состояния poller, `last_error`, `last_success`, `missed_cycles` — операционные сбои не видны через API |
| `get_telemetry_quality` | Считает 80 слотов с дублированными алиасами; `active_registers` захардкожен `[184]` |
| `domain/telemetry.py to_full_dict` | 30 слотов без producer; `errors.modbus` игнорирует `snapshot.error`; `verification` никогда не заполняется; `total_power` имеет нестабильную схему |
| `extended_register_map.py` vs `register_metadata.py` | Конфликт типов 186–188, формулы 90/91, `production_allowed` 183/191, confidence; каталог может обещать одно, а вернуть другое |
| `build_catalog` | `historical` всегда `true` (вычисляется из того же множества) — бесполезный флаг |
| `_flat_live` | `p_grid/p_load` всегда null; `p_sun` — частичная сумма |
| `get_stats_summary` | Нет валидации параметра, смешанные source/quality, нет единиц |
| `build_series` | Только средние, `unit=""` для пустого, тихая обрезка до 1000 точек |
| Импорт `app` | ASGI-импорт минует `__main__`, получается legacy-ветка прямого Modbus; global SQLite с относительным путём |
| CORS | `allow_origins=["*"]` вместе с `allow_credentials=True` — небезопасная комбинация |

Любая из этих правок требует отдельного разреения владельца и деплоя; в Stage 60 не выполнялась.

## 9. Каталог управления (WRITE не выполнялся)

⚠️ Все строки ниже — **потенциальные записи**. В Stage 60 не выполнялась ни одна FC06/FC16, не создавался второй master.

| Функция | Регистр | Операция | Ограничение / риск | Верификация в будущем |
|---|---:|---|---|---|
| `max_solar_power_limit` | 230 | FC06 | 0–12000 Вт; адрес не подтверждён для AM3 | FC03 + HMI; снапшот → restore |
| `max_charge_current` | 232 | FC06 | 0–100 A; ошибка масштаба → перезаряд АКБ | FC03 + HMI |
| `max_discharge_current` | 233 | FC06 | 0–100 A; глубокий разряд / обесточивание | FC03 + HMI |
| TOU enable (глобальный) | 248 | FC06 | 0/1; включение неверной раскладки | FC03 248 + HMI |
| TOU time 1–6 | 250–255 | FC06/FC16 | HHMM, монотонность, 6 слотов; формат не подтверждён | FC03 250–255 |
| TOU power 1–6 | 256–261 | FC06/FC16 | **конфликт**: старый код пишет SOC в 256 | FC03 + HMI после сверки карты |
| TOU voltage 1–6 | 262–267 | FC06/FC16 | ×0.01 V; масштаб не подтверждён | FC03 + HMI |
| TOU SOC 1–6 | 268–273 | FC06/FC16 | 0–100 %; kbialek явно указывает 268, не 256 | FC03 268–273 |
| TOU slot enable 1–6 | 274–279 | FC06/FC16 | 0/1; рассинхрон с 248 | FC03 274–279 |
| Grid Charge | 258 (недостоверно) | FC06 | семантика не подтверждена; запрещено | только после верификации |
| Режим Selling First / Zero Export | адрес неизвестен | WRITE (концепция) | регуляторные последствия | невозможно без адреса |
| Лимит экспорта | адрес неизвестен | WRITE (концепция) | переэкспорт | невозможно |
| Generator Charge | адрес неизвестен | WRITE (концепция) | повреждение генератора | невозможно |
| `POST /write` старого gateway | любой | FC06 | был без аутентификации и с CORS `*`; удалён в stage 10 | не восстанавливать |
| `emergency-stop/resume` старого gateway | — | команда шлюза | не останавливает инвертор, только блокирует write | не восстанавливать |

Критический блокер: раскладка TOU конфликтует (`256=SOC` в старом коде против `256=Power`, `268=SOC` в независимой карте), ни один адрес не подтверждён официально для AM3. Пока карта 248–279 не верифицирована для конкретной прошивки, любые WRITE-операции запрещены.

`backupLoadPower` — это телеметрия, не команда; путать нельзя.

## 10. Безопасная архитектура управления (дизайн, не реализация)

```
Android UI (local draft) → API contract → Server validation → Audit log
        ↑                                                          │
        └──────── status / verification / rollback ────────────────┘
```

1. **UI**: экраны «Режим работы», «Лимиты», «Зарядка», «TOU» редактируют только локальный черновик с валидацией диапазонов и 6 слотов без пересечений. Кнопка «Применить» не отправляет сеть; статус «будет доступно в будущей версии». Никогда не показывать «Применено инвертором» без read-back.
2. **API contract** (feature flag, default OFF): `GET /api/v1/control/capabilities`, `GET /api/v1/control/state`, `POST /api/v1/control/commands` (`dryRun=true` по умолчанию, `idempotencyKey`), `GET .../commands/{id}`, `POST .../commands/{id}/rollback`. TLS + auth, CORS-whitelist, `writeEnabled=false` → 403.
3. **Server validation**: whitelist `controlId → RegisterDefinition` (адрес/тип/масштаб/диапазон/enum), согласованность TOU, cooldown 5 с, ≤2 одновременных записи, ровно один Modbus-master, проверка Unit ID через FC03 reg 184; только FC06/FC16 после верификации; FC05/FC15 не использовать.
4. **Audit log**: append-only SQLite, `timestamp, actor, commandId, controlId, unitId, address, oldRaw, newRaw, fc, reason, result, verification, rollback`; секреты не логируются.
5. **Status**: `DRAFT → VALIDATING → AWAITING_CONFIRM → APPLIED → VERIFIED | FAILED | ROLLED_BACK`; `applied=true` только после FC03-совпадения.
6. **Verification**: немедленный FC03 read-back (для TOU — весь блок 248–279) + сверка с HMI, проверка соседних регистров.
7. **Rollback**: FC03-снапшот до записи → инверсная FC06/FC16 → повторный FC03; global kill-switch и backup конфигурации инвертора до первого write.

## 11. Тесты и проверки

- `./gradlew testDebugUnitTest --offline`: **283/283 PASS** (276 прежде + 7 новых Stage 60, включая Paparazzi-снимки).
- `./gradlew lintDebug assembleDebug assembleDebugAndroidTest --offline`: **BUILD SUCCESSFUL**.
- Новые проверки: все 23 `production_allowed` параметра имеют target в full-модели; каталожные имена WS вместо legacy-алиасов; мульти-алиасы energy/status; пересчёт `stale`; неразбираемое время не выдумывает stale; отсутствующие значения остаются null; мёртвые ключи и «365d» отсутствуют в экранах; flat REST сохраняет `inverterId` и `load_power`.
- ADB-устройства/эмулятора нет (`emulator-5554 offline`, AVD не создан): физический UI и непрерывная анимация Lottie остаются непроверенными.
- Старые Paparazzi-снимки остаются актуальными: тесты прошли без перезаписи эталонов.

## 12. Точный список изменённых файлов

**Основной код (12):**
1. `app/src/main/java/com/sunlink/svitgrid/data/dto/TelemetryFreshness.kt` — новый
2. `app/src/main/java/com/sunlink/svitgrid/data/dto/ComprehensiveDto.kt`
3. `app/src/main/java/com/sunlink/svitgrid/data/dto/WebSocketDto.kt`
4. `app/src/main/java/com/sunlink/svitgrid/data/dto/LiveDataFullMapper.kt`
5. `app/src/main/java/com/sunlink/svitgrid/data/dto/ApiResponse.kt`
6. `app/src/main/java/com/sunlink/svitgrid/data/map/WsToFullFieldMap.kt`
7. `app/src/main/java/com/sunlink/svitgrid/data/repository/DataRepository.kt`
8. `app/src/main/java/com/sunlink/svitgrid/viewmodel/MainViewModel.kt`
9. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/HomeScreen.kt`
10. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/EnergyScreen.kt`
11. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/LoadScreen.kt`
12. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/AnalyticsScreen.kt`

**Тесты (2):**
13. `app/src/test/java/com/sunlink/svitgrid/integration/Stage60FunctionalCompletenessTest.kt` — новый
14. `app/src/test/java/com/sunlink/svitgrid/ui/redesign/Stage54StitchImplementationTest.kt`

**Документ (1):**
15. `docs/stages/stage60-functional-completeness.md` — этот файл.

Не трогались: `мобильное приложение.txt` (неотслеживаемый файл пользователя), backend, `.env`, SQLite, production.
