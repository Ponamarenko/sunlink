# Stage 63 — Telemetry Pipeline Completion & Android Data Integration

База: `48e26f78e028ada1ce376999cb452c09fc69e2f4` (Stage 62).
Production не изменялся. Активная Modbus-карта осталась `{184}`. Ни одного FC06/FC16, физического опроса, APK или Release не было.

## 1. Что было обнаружено

По результатам Stage 62 и повторному чтению кода подтверждены потери:

| Потеря | Место | Причина |
|---|---|---|
| `pv.total_power` / `p_sun` | WS | Значение вычислялось только в REST full/flat, не добавлялось в `TelemetrySnapshot.values`; Android читал несуществующий `p_sun` |
| `total_pv_energy_low` | Android WS mapper | Маппер запрашивал `total_pv_energy` вместо каталожного `total_pv_energy_low` |
| `p_grid` | REST flat | `_flat_live()` жёстко писал `None`, хотя `grid_power` мог присутствовать в snapshot |
| `p_load` | REST flat | `_flat_live()` жёстко писал `None`, хотя `load_power` мог присутствовать |
| Ложная свежесть extended | Poller → Hub | Старые `TelemetryValue` переносились в новый snapshot, envelope timestamp/sequence обновлялись; downstream видел «свежие» данные |
| `last_success` при ошибке | Poller | Обновлялся при наличии любых values, включая только перенесённые |
| Старые badge/анимации | Android | `isConfirmed()` не различал `carried_over` и реально обновлённое поле |

Дополнительно: Stage 60 тест `ws merge recomputes stale...` был привязан к фиксированной дате `2026-11-29T10:00:00Z` и стал время-зависимым; заменён на относительные timestamp'ы.

## 2. Изменённые файлы

**Backend (4 + 1 тест):**
1. `sunlink-svitgrid/server/domain/telemetry.py`
2. `sunlink-svitgrid/server/services/deye_polling_service.py`
3. `sunlink-svitgrid/server/services/telemetry_hub.py`
4. `sunlink-svitgrid/server/deye_gateway.py`
5. `sunlink-svitgrid/server/tests/test_stage63_pipeline_completion.py` — новый

**Android (7 + 2 теста):**
6. `app/src/main/java/com/sunlink/svitgrid/data/dto/ComprehensiveDto.kt`
7. `app/src/main/java/com/sunlink/svitgrid/data/dto/WebSocketDto.kt`
8. `app/src/main/java/com/sunlink/svitgrid/data/dto/ApiResponse.kt`
9. `app/src/main/java/com/sunlink/svitgrid/data/dto/LiveDataFullMapper.kt`
10. `app/src/main/java/com/sunlink/svitgrid/data/map/WsToFullFieldMap.kt`
11. `app/src/main/java/com/sunlink/svitgrid/data/repository/DataRepository.kt`
12. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/TelemetryHelpers.kt`
13. `app/src/test/java/com/sunlink/svitgrid/integration/Stage63PipelineCompletionTest.kt` — новый
14. `app/src/test/java/com/sunlink/svitgrid/integration/Stage60FunctionalCompletenessTest.kt` — фикс время-зависимого теста

**Документ (1):**
15. `docs/stages/stage63-telemetry-pipeline-completion.md`

Экраны, навигация, дизайн-система, Stitch-определения и `мобильное приложение.txt` не менялись.

## 3. Устранённые потери данных

| Параметр | Было | Стало |
|---|---|---|
| `pv.total_power` | Только REST full; в WS отсутствовал | Добавлен в `to_read_all_dict()` как `pv_total_power` с `confidence=calculated`, `origin=calculated`; Android map `pv_total_power → pv.total_power` |
| `p_sun` | REST partial sum; WSMapper читал несуществующий ключ | REST сохранил legacy-семантику (совместимость); Android берёт `pv_total_power`, затем fallback `p_sun` |
| `total_pv_energy_low` | Android WSMapper читал `total_pv_energy` | Читает `total_pv_energy_low`, затем legacy fallback |
| `p_grid` | Всегда `None` в `_flat_live` | Берёт `normalized_value` из `grid_power`; при отсутствии остаётся `null`. Android `LiveRawDto.grid_power` + fallback |
| `p_load` | Всегда `None` в `_flat_live` | Берёт `normalized_value` из `load_power`; Android сохранил fallback |
| Per-field timestamp | Один envelope timestamp | `last_updated`, `origin`, `carried_over` в каждом Measurement; Android копирует их в `MeasurementValueDto` |
| Sequence | Воспринимался как обновление всех полей | `updated_fields` / `stale_fields` в статусе и WS frame; `isConfirmed()` отвергает `carried_over` |

Совместимость: все старые ключи REST/WS сохранены; новые поля аддитивные. Частичная сумма `p_sun` оставлена ради старых клиентов, полная сумма доступна отдельно как `pv_total_power` с явным `confidence=calculated`.

## 4. Поля, которые теперь реально доходят до Android

| Поле | Источник | REST | WS | Android DTO → model → UI |
|---|---|---|---|---|
| `battery.soc` (184) | Active poll | `/api/live/raw`, `/api/telemetry/full` | `battery_soc` | `batterySoc` → Home/Battery/Diagnostics |
| `pv.total_power` | calculated | `pv.total_power`, `p_sun` | `pv_total_power` | `pv.total_power`, `pSun` → Home/Solar/Energy |
| `battery.total_*_energy` (72/74) | Extended flag off | full + generic flat | `total_battery_charge_low/discharge_low` | `totalBatteryCharge/Discharge` → All Parameters |
| `pv.total_energy` (96) | Extended flag off | full + flat | `total_pv_energy_low` | `totalPvEnergy` → All Parameters |
| `grid.power` (169) | Diagnostic/not allowed | `p_grid` при наличии | `grid_power` | `pGrid` → Home/Grid/Energy |
| `load.power` (175) | Extended flag off | `p_load` при наличии | `load_power` | `pLoad` → Home/Load/Energy |
| `battery.power` (190) | Candidate only | full/flat | `battery_power` | `pBatt` → Home/Battery (conflict сохранён) |

Уточнение SOC (Stage 64): `battery_soc` (регистр 184) — единственный параметр с **живым** значением в default production; он проходит `DeyePollingService → snapshot → REST/WS → InverterData → UI`. Все остальные строки таблицы — контрактно доступные поля, но при выключенном extended polling их значения остаются `null`. Противоречия в коде нет: расхождение было только в формулировке итогового сообщения Stage 63.

## 5. Параметры, которые всё ещё недоступны

- 22 из 23 extended-allowlist адресов при выключенном `SUNLINK_EXTENDED_POLLING` (183, 191, 70–77, 96, 108, 109–114, 150, 175, 186–188, 192) — контракт есть, значения `null`.
- Кандидаты 90, 91, 190 — не в active/extended allowlist; конфликты offset/scale/sign не разрешены.
- Не разрешённые картой: 73,75,78,80,81,82,97,151,164–172,173,174,182,189,194,103,104.
- BMS и 28 phantom-полей full-модели — нет producer'ов; остаются «Немає даних».
- TOU 248–279 — `CONFLICT` из Stage 62, не читается и не записывается.

## 6. Как исправлена проблема stale/sequence

- `TelemetryValue` получил поля `last_updated`, `origin`, `carried_over` (defaults backward-compatible). `to_dict()` отдаёт их в REST и WS.
- `DeyePollingService._run_cycle()` переносит расширенные значения с `carried_over=True`; только реально декодированные в текущем цикле получают `origin=extended_poll`, `last_updated=ts`, `carried_over=False`. Активные значения получают `origin=active_poll`.
- `last_success_utc` обновляется **только** если в цикле было 실제 обновление (`active` или `extended`). Если обновлений нет, снимок получает `stale=True` и `connection_ok=False`, даже если старые values перенесены.
- `TelemetryHub.publish()` вычисляет `updated_fields` и `stale_fields` из per-field метаданных и публикует их в `status` (REST `/status`, `/api/telemetry/quality`, WS `status`). sequence по-прежнему монотонен, но больше не означает «все поля новые».
- Android `LiveDataFullMapper` копирует per-field метаданные, предпочитает `status.stale` и не перезаписывает поля, отсутствующие в кадре. `TelemetryHelpers.isConfirmed()` возвращает false для `carried_over`.

## 7. Изменения REST/WS контрактов

Добавлено (без удалений):

- Measurement: `last_updated`, `origin`, `carried_over`.
- `pv_total_power` в flat/WS payload как Measurement с `confidence=calculated`.
- `/api/telemetry/full`: `sequence` (уже в Stage 61) + новые ключи в каждом item.
- `/api/live/raw`: `p_grid`/`p_load` теперь отражают реальные `grid_power`/`load_power`; `stale`/`sequence` сохранены.
- WS `status`: `stale`, `updated_fields`, `stale_fields`; top-level `sequence`.
- `/status`, `/api/telemetry/quality`: `updated_fields`, `stale_fields` через published status.

Старые клиенты (Android 2.58.0) продолжают работать: все прежние ключи и типы сохранены.

## 8. Изменения Android DTO, моделей и UI

- `MeasurementValueDto` / `WsMeasurementDto`: `last_updated`, `origin`, `carried_over`; `WsStatusDto`: `stale`, `updated_fields`, `stale_fields`; `LiveDataMessageDto`/`TelemetryFullDto`: `sequence`.
- `WsToFullFieldMap`: `pv_total_power → pv.total_power` (41 → 42 target-полей).
- `WebSocketTelemetryMapper`: `pSun` из `pv_total_power`, `totalPvEnergy` из `total_pv_energy_low`; `pGrid`/`pLoad` из реальных WS-ключей.
- `LiveRawDto`: `grid_power`, `pv_total_power`; `DataRepository` использует их как приоритетные перед legacy `p_grid`/`p_sun`.
- `LiveDataFullMapper`: per-field timestamp и provenance, `stale` из статуса, sequence.
- `TelemetryHelpers.isConfirmed()`: перенесённые значения не дают «свежий» бейдж/анимацию.
- Compose-экраны не изменялись: данные доходят через существующий `fullTelemetry`/`uiState`.

## 9. Тесты и результаты

Python: `python3 -m unittest discover -s tests -p 'test_*.py'` из `sunlink-svitgrid/server` — **428/428 PASS** (было 416/416; +12 новых Stage 63).

Android: `./gradlew testDebugUnitTest --offline` — **290/290 PASS** (было 283/283; +7 новых Stage 63). Первый прогон выявил время-зависимый тест Stage 60 (фиксированный `2026-11-29T10:00:00Z`); тест переведён на относительные timestamp'ы и повторно пройден.

Новые Python-проверки: provenance полей, перенос extended без relabel, failed cycle без обновления last_success, `updated_fields`/`stale_fields` в hub и WS, sequence без ложной свежести, null vs zero vs missing, `pv_total_power` в flat/WS, `p_grid`/`p_load` из реальных значений, REST↔WS parity, отсутствие лишних Modbus-вызовов, legacy keys, контракт каталога Stage 62 без изменений, один poller.

Новые Android-проверки: WS frame с новыми полями → `InverterData`, per-field provenance в DTO, неполный WS не перезаписывает REST-поля, null/zero/carried_over различны, ViewModel получает `pv.total_power` и sequence, MockWebServer REST JSON с `grid_power`/`pv_total_power`, исходные guard'ы маппингов.

## 10. Состояние до и после Stage 63

| Аспект | До | После |
|---|---|---|
| Владелец Modbus | один poller | один poller (без изменений) |
| Активные регистры | `{184}` | `{184}` |
| `p_grid` / `p_load` в REST | всегда null | реальное значение или null |
| PV сумма в WS | отсутствует | `pv_total_power` с calculated confidence |
| `total_pv_energy_low` в Android WS | не читался | читается |
| Перенос extended | новое время/sequence | `carried_over=True`, старое `last_updated` |
| `last_success` | обновлялся при любых values | только при реальном обновлении |
| Android свежесть | только envelope stale | per-field provenance + `isConfirmed()` |
| Python tests | 416 | 428 |
| Android tests | 283 | 290 |

## 11. Подтверждение ограничений безопасности

- Единственный владелец Modbus сохранён; новый client/master/poller не создавался.
- Активная карта регистров и feature flags не менялись; 90/91/190 и TOU не добавлены в опрос.
- FC06/FC16 и любые записи не выполнялись; физических экспериментов не было.
- Production backend, `.env`, SQLite, gateway, poller, TLS/DNS/сеть и инвертор не изменялись и не перезапускались.
- APK и GitHub Release не публиковались; build artifacts не коммитятся.
- `мобильное приложение.txt` сохранён без изменений.
- Stage 64 не начинался — требуется отдельное согласование.

Commit Stage 63 создан в `main` после отчёта; hash сообщается в финальном ответе (`git log -1 --grep='Stage 63'`).
