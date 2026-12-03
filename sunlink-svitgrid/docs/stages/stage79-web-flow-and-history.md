# Stage 79 — Web Energy Flow and History Accuracy

База: `02315ccf81b8bfbc462b024fc99da0f73489ba09` (Stage 78).
Только репозиторий; production API для знаков/направлений **не использовался**. Источники — код normalizer/register map, REST/WS контракты и Android DTO/хелперы.

## 1. Таблица подтверждённых ключей

| Ключ | Источник / адрес | Тип, scale, единица | Знак | Свежесть/качество | Направление |
|---|---|---|---|---|---|
| `pv.total_power` | 186–188, `PHYSICALLY_VERIFIED`, Android `pvFlowDirection` | U_WORD ×1 W (extended map) | неотрицательная генерация | `valid`, `origin=calculated`/`extended_poll`, carried_over possible | **confirmed PV → inverter** при >1 W, не null/stale/carried |
| `grid.power` | 169, S_WORD ×10 W, `MODEL_COMPATIBLE` | sign conflict SG02LP1 ×10 vs SG01LP1 ×1 | **не доказано** | часто null | UNKNOWN |
| `load.power` | 175 (Extended) vs 178 (Source B/таблица A) | S_WORD ×1 W | семантика conflict | часто null | UNKNOWN |
| `battery.power` | 190, S_WORD ×1 W, candidate ×0.1 | знак заряд/разряд conflict | **не доказано** | часто null | UNKNOWN |
| `battery.soc` | 184, U_WORD ×1 %, PHYSICALLY_VERIFIED |без направления | — | valid / carried | не используется для стрелки |
| `grid.import_energy`, `grid.export_energy`, `battery.daily_*` | 76/77, 70/71, U_WORD ×0.1 kWh | беззнаковые счётчики | — | valid / carried | не показывают мгновенный поток |

В Android есть прямое противоречие: `InverterData.gridDirection` считает `pGrid > 0` экспортом, а `TelemetryHelpers.gridFlowDirection` — импортом. Это дополнительное доказательство, что знак сети не подтверждён. Battery direction в Android явно `UNKNOWN`.

## 2. Изменения схемы

- `flowState(full, kind, stale)` возвращает активный поток **только** для PV при валидном `>1 W`, `quality≠stale/unavailable/error`, `!carried_over`, не global stale.
- Для grid/load/battery направление всегда `null`; линии нейтральные, без `marker-end`, с текстом «Напрямок не підтверджено».
- `null`, `0`, stale, carried_over и неподтверждённые поля дают нейтральное состояние без стрелки и анимации.
- Стрелка и текстовая подпись дублируют направление; `@media (prefers-reduced-motion: reduce)` отключает анимацию.
- SVG получил `<title>`, `<desc>` и подписи линий (`flow-caption`) для доступности.

## 3. История и CSV

- Подписи графика теперь показывают период, интервал из `interval_seconds`, время начала/конца ряду и число пропущенных точек.
- Различаются состояния: «Помилка завантаження історії», «Історія недоступна», «У цьому періоді немає підтверджених точок», валидный ряд.
- Пропуски не интерполируются и не агрегируются на клиенте; `gap=true`/`value=null` разрывают линию.
- `toCsv()` экспортирует уже загруженный ряд без новых запросов: `timestamp,parameter,period,value,gap,samples`. Пропуск сохраняет timestamp, пустое `value` и `gap=true`; реальный `0` остаётся нулём.

## 4. Изменённые файлы

1. `web/src/telemetry.js` — `FLOW_EVIDENCE`, `flowState()`, защита направления.
2. `web/src/dashboard.js` — схема с confirmed-only стрелками, подписи, CSV-кнопка, meta истории.
3. `web/src/history.js` — `formatInterval`, `historyAxisLabels`, `historyStatus`, `toCsv`.
4. `web/src/main.js` — `historyError`, CSV download через Blob.
5. `web/styles.css` — flow-active/neutral, arrow, reduced-motion, chart-meta, disabled button.
6. `web/tests/flow.test.js` — новый, 4 теста.
7. `web/tests/history.test.js` — тесты CSV/интервала/осей/статуса.
8. `web/README.md` — обновлённые инструкции и ограничения.
9. `docs/stages/stage79-web-flow-and-history.md` — этот отчёт.

## 5. Тесты и проверки

- `cd web && npm test` — **24/24 PASS** (Stage 78: 18/18; +6).
- `cd web && npm run build` — BUILD OK; `dist/` удалён после проверки.
- `node --check` всех JS — SYNTAX_OK.
- Paparazzi/Android не менялись; backend не менялся.

Новые тесты закрепляют: только PV активен; zero/null/stale/carried не активируют поток; grid/load/battery никогда не показывают направление; reduced-motion в CSS и текстовая подпись присутствуют; CSV сохраняет пропуски и timestamps; интервалы/оси/статусы берутся из API-метаданных.

## 6. Ограничения

- Grid voltage 150 остаётся неподтверждённым и не используется как достоверное напряжение.
- Направление сети/нагрузки/батареи остаётся UNKNOWN до верификации знаков на конкретной прошивке AM3.
- История доступна только для шести перечисленных рядов; `load_power` не рисуется.
- Web не разворачивался на production.

## 7. Подтверждение границ

Production API не использовался для проверки направлений/знаков; состояние сервера не менялось. FC06/FC16 и реальные Modbus-запросы не выполнялись. Backend, Android, `.env`, feature flags, Modbus polling, инвертор, Ebyte, MikroTik и TLS/DNS не затронуты. APK/Release не публиковались. `мобильное приложение.txt` сохранён.

Commit Stage 79 создаётся после отчёта; hash сообщается в финальном ответе.
