# SunLink Web

Надёжный read-only dashboard для desktop и mobile на базе существующего SunLink backend. Stage 78: аудит контрактов, восстановление связи, мобильный UX и история по реальным рядам.

## Стек и обоснование

- **Vanilla ES modules + CSS + Node built-in `node:test`**, без npm-зависимостей.
- В репозитории нет JS-тулчейна; production — Python/FastAPI + Android/Gradle. Добавление React/Vite создало бы новый lockfile ради одного клиента, поэтому выбран воспроизводимый статический подход.
- Модули: `api` (REST/WS + reconnect), `config` (base URL), `telemetry` (WS→full merge, freshness), `format`, `history` (gap-aware series + selector), `dashboard` (UI), `main` (bootstrap).

## Локальный запуск

```bash
cd sunlink-svitgrid/web
npm start     # http://127.0.0.1:4173/
npm test
npm run build # dist/
```

`npm start` поднимает `python3 -m http.server` из каталога `web` (ES-модули требуют HTTP, не `file://`).

Backend по умолчанию: `https://sunlink.pp.ua:9443`. Меняется в UI («Налаштування»), сохраняется в `localStorage`. WS URL выводится автоматически: `https://…:9443` → `wss://…:9443/ws`. Текущий backend авторизации не требует; клиент поддерживает необязательный `X-API-Key` (только `sessionStorage`) для будущих версий.

## Используемые API

- `GET /api/telemetry/full` — initial snapshot, категории `pv/battery/grid/load/inverter/energy/...`.
- `GET /api/telemetry/quality` — `last_success`, `last_error`, `error_count`, `last_cycle_ms`, `cycles`, `failed_cycles`, `missed_cycles`, `polling_state`, `extended_polling`.
- `GET /api/history/series?parameter=<id>&period=24h|7d|30d` — история с `points[] {timestamp, value, gap, samples}`, `available_points`, `missing_points`, `unit`.
- `WS /ws` — кадры `live_data` с плоскими параметрами и `status.updated_fields`/`stale_fields`.

Один initial REST load и один WebSocket на страницу; Modbus не опрашивается клиентом.

## Реально доступные ряды истории

Проверено read-only через `/api/history/series` 2026-12-03:

| parameter | unit | available_points / count |
|---|---|---:|
| `pv_total_power` | W | 289 / 289 |
| `battery_soc` | % | 289 / 289 |
| `daily_grid_import` | kWh | 289 / 289 |
| `daily_grid_export` | kWh | 289 / 289 |
| `daily_battery_charge` | kWh | 289 / 289 |
| `daily_battery_discharge` | kWh | 289 / 289 |

`load_power` возвращает 0 доступных точек — в селектор графика не включён. Линия разрывается на `gap=true` или `value=null`; пустой ряд показывает «У цьому періоді немає підтверджених точок».

## Состояние данных

- `null` → «—», реальный `0` показывается как `0`.
- `carried_over` → «Оновлюється»; по истечении срока → «Дані застаріли» без сокрытия числа.
- `stale`/offline/reconnect → общий badge и предупреждение; последнее значение остаётся видимым с явной отметкой.
- Поздние/дублированные WS-кадры (`sequence` меньше текущего) не перезаписывают новое состояние.
- Кадр, пришедший до REST, буферизуется и применяется после initial load.
- Панель «Якість даних» показывает длительность цикла, ошибки и пропуски.

## Доступность и мобильный UX

- Skip-link, `role="tablist"`/`role="tabpanel"`, `aria-selected`, `aria-pressed`, `aria-label` на графике и настройках, видимый `:focus-visible`.
- Вкладки горизонтально прокручиваются на узком экране; таблицы — в `.table-scroll`; селектор рядов и периоды переносятся; модалка ограничена шириной экрана.

## Ограничения

- Grid voltage (reg 150) остаётся неподтверждённым и не показывается как достоверное.
- Load power, grid power/frequency/current, battery current/power/temperature остаются недоступными из-за conflicts Stage 62/64/76.
- Battery voltage отображается только если backend реально отдаёт поле (production flag `SUNLINK_TELEMETRY_BATTERY=false`).
- Web-клиент не разворачивался на production; APK/Release не собирались.
