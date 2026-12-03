# Stage 78 — Web Dashboard Reliability

База: `184dd70de1544e8262f10576c0a1d1f5a274d908` (Stage 77).
Только локальный репозиторий. Production, backend, `.env`, feature flags, Modbus, инвертор и сеть не изменялись. APK/Release не публиковались.

## 1. Аудит контрактов

Web использует те же JSON-ключи, что и Android `TelemetryFullDto`/`WsMeasurementDto`: `normalized_value`, `raw_value`, `unit`, `confidence`, `quality`, `address`, `timestamp`, `verification`, `last_updated`, `origin`, `carried_over`. WS-плоские ключи (`battery_soc`, `pv1_power`, `total_pv_energy_low`, `pv_total_power`, `daily_grid_import`, ...) совпадают с `WsToFullFieldMap` Android.

Read-only проверка production WS показала 19 плоских параметров, включая `pv_total_power`, и `status.updated_fields`/`stale_fields`. REST full содержит 10 категорий и `sequence`. Расхождений cat/единиц, требующих правки Android, не найдено: исправления сделаны только в web-клиенте.

Неподтверждённые параметры (grid voltage 150, load power, grid power/frequency/current, battery V/I/P/temperature) не выдаются web как достоверные.

## 2. Исправления надёжности

| Проблема Stage 77 | Исправление |
|---|---|
| WS-кадр мог прийти до REST и был отброшен | `main.js` буферизует кадры в `pendingFrames` и применяет их после initial load |
| Поздний/дублированный кадр мог перезаписать свежее состояние | `applyWsFrame()` игнорирует `sequence < current.sequence`; равный sequence применяется |
| Нет явной диагностики качества в UI | Добавлена панель «Якість даних»: `last_success`, `last_cycle_ms`, cycles/failed/missed, polling_state, last_error |
| История была привязана только к `pv_total_power` | Селектор из 6 реально доступных рядов; `load_power` исключён (API возвращает 0 точек) |
| Пустой ряд/endpoint failure выглядели одинаково | `historySummary()` различает «Історія недоступна», «немає підтверджених точок» и число доступных точек |
| Reconnect не обновлял quality | При `state=open` выполняется `GET /api/telemetry/quality` |
| Утечка состояния при смене backend URL | Generation counter в `main.js`: старые async/handler'ы не меняют UI |
| Node 24 имеет global `WebSocket`, из-за чего тестовая инъекция `websocketImpl: null` случайно открывала реальный WS | Конструктор `ApiClient` различает «передано явно null» и «нет опции» через `hasOwnProperty`; теперь отсутствие реализации честно даёт `unavailable` |

`carried_over` остаётся видимым как «Оновлюється», stale — как «Дані застаріли», `null` — «—», реальный `0` не подменяется.

## 3. Мобильный UX и доступность

- Skip-link «Перейти до даних».
- `role="tablist"` / `role="tab"` / `role="tabpanel"`, `aria-selected`, `aria-pressed` на периодах и рядах, `aria-label` на графике и кнопке настроек.
- Видимый `:focus-visible` контур; табы прокручиваются горизонтально без полосы прокрутки; таблицы обёрнуты в `.table-scroll`.
- Селектор рядов и periods переносятся на узком экране; dialog ограничен `92vw`.

## 4. Фактические endpoints

- `GET /api/telemetry/full`
- `GET /api/telemetry/quality`
- `GET /api/history/series?parameter=<id>&period=24h|7d|30d`
- `WS /ws` (`live_data`)

Авторизация backend не требуется; клиент поддерживает необязательный `X-API-Key` без изменений сервера. Реальные history series подтверждены read-only: `pv_total_power`, `battery_soc`, `daily_grid_import`, `daily_grid_export`, `daily_battery_charge`, `daily_battery_discharge` (289/289 points за 24h). `load_power` — 0/289, в график не включён.

## 5. Изменённые файлы

1. `web/src/api.js` — уточнение reconnect/stop состояния (без новых зависимостей)
2. `web/src/telemetry.js` — защита от поздних кадров
3. `web/src/history.js` — реальный список рядов и `historySummary()`
4. `web/src/dashboard.js` — селектор истории, quality panel, ARIA/skip-link, table-scroll
5. `web/src/main.js` — буфер кадров, смена параметра истории, generation guard, quality refresh
6. `web/styles.css` — мобильные и accessibility стили
7. `web/README.md` — обновлённые инструкции и ограничения
8. `web/tests/telemetry.test.js`, `web/tests/history.test.js`, `web/tests/api.test.js` — новые случаи
9. `docs/stages/stage78-web-reliability.md` — этот отчёт

## 6. Тесты и проверки

- `cd web && npm test` — **18/18 PASS** (Stage 77: 14/14; +4: late frame, history selector/summary, WS stop/unavailable, fake-impl injection).
- `cd web && npm run build` — **BUILD OK**; `dist/` после проверки удалён, в Git не добавлялся.
- `node --check` для всех JS — **SYNTAX_OK**.
- Backend suite (без изменений) — **486/486 PASS**.
- Python backend (без изменений) — 486/486 PASS (Stage 77 baseline).

Paparazzi-эталоны не перезаписывались: визуальный baseline Android не менялся.

## 7. Ограничения

History endpoint реально возвращает данные только для шести перечисленных параметров;остальные series не рисуются. Grid voltage остаётся «Перевіряється»; конфликтные параметры не активируются. Web не разворачивался на production; Deployment/web hosting — отдельная задача.

## 8. Подтверждение границ

Production API читался только read-only; состояние сервера не менялось. FC06/FC16 и реальные Modbus-запросы не выполнялись. Android-код не менялся. `.env`, systemd, TLS/DNS, SQLite, feature flags, инвертор, Ebyte и MikroTik не трогались. APK и GitHub Release не публиковались. `мобильное приложение.txt` сохранён.

Commit Stage 78 создаётся после отчёта; hash сообщается в финальном ответе.
