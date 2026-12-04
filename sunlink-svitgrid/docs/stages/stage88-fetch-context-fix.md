# Stage 88 — Fix Web UI fetch context error

База: `776d199` (Stage 87). Production не менялся: `.env`, Modbus, polling, Android, backend не тронуты, сервис не перезапускался.

## Диагноз

Симптом: при нажатии «Перевірити» — `TypeError: 'fetch' called on an object that does not implement interface Window`.

Точная цепочка: `main.js:35` (`onTestConnection`) создаёт `new ApiClient(normalized, { apiKey: key })` → `ApiClient.getHealth()` → `request()` → `this.fetchImpl(...)`. В `api.js` `fetchImpl` захватывался как **непривязанная ссылка** на функцию: `typeof fetch === "function" ? fetch : null`. Вызов `this.fetchImpl(...)` передаёт `this = ApiClient`, а браузерный `window.fetch` требует `this === window` и бросает TypeError.

В Node `fetch` — свободная функция, не проверяющая `this`, поэтому 53 предыдущих теста проходили и баг не ловился. Воспроизведение с strict-`this` функцией в Node даёт дословно ту же ошибку.

## Исправление

`web/src/api.js`: при захвате нативного fetch добавить `fetch.bind(globalThis)` (в браузере `globalThis === window`). Инъекция `fetchImpl` в тестах остаётся без изменений — mock'и используются как есть, их контракт не сломан.

`web/tests/api.test.js`: +2 регрессионных теста:
- strict-`this` fetch (эмуляция браузерной семантики) → `health ok`, `auth_enabled false`, ошибки нет;
- инъекция mock'а используется как есть, без привязки.

Доказательство в обе стороны: до правки strict-fetch воспроизводит ошибку, после — возвращает `health ok`.

## Проверка

| Набор | Результат |
|---|---|
| `npm test` | **55/55** (было 53) |
| `node --check` всех JS | OK |
| `npm run build` | `web/dist` (9 файлов), `fetch.bind` в сборке присутствует |

E2E на пересобранном `web/dist` против реального backend (demo, HTTP 18800) с браузерной семантикой `fetch`/`WebSocket` (strict `this`): same-origin base, health probe, REST full/quality, WS ticket, WS `live_data`, `applyWsFrame`, history 289 точек, смена backend URL с ключом, сетевая ошибка — **9/9 сценариев OK**.

**Важно:** `web/dist` в Stage 87 был собран до фикса; исправление вступает в силу только после пересборки (выполнена) и копирования на production.

## Реальный браузер

Playwright Chromium 131 (headless) — установлен локально в `/tmp/opencode/pw`, в репозиторий не добавлялся. Результат приёмки исправленной сборки:

- страница `http://127.0.0.1:18800/app/` загружается, title корректен;
- видимой ошибки `'does not implement interface Window'` нет;
- кнопка «Перевірити» отправляет `GET /api/health` (200 в journal backend), в консоли **0 ошибок**;
- получено 9 WebSocket-кадров `live_data`; dashboard отображает живые значения (SOC 85 %, PV 449 W в demo-режиме);
- скриншот: `/tmp/opencode/stage88-dashboard.png`.

В старом Firefox headless окружения (`RenderCompositorSWGL failed mapping default framebuffer`) приёмка невозможна — поэтому использован Chromium. Демо-значения в скриншоте явно помечены интерфейсом как `demo_simulator` и в report как реальные не выдаются.

## Изменённые файлы

- `web/src/api.js` — `fetch.bind(globalThis)` + комментарий.
- `web/tests/api.test.js` — 2 регрессионных теста.
- `docs/stages/stage88-fetch-context-fix.md` — отчёт.

## Production

Не разворачивался по отдельному разрешению. Для deployment: пересобрать `web/dist` (готово), скопировать на production и перезапустить `sunlink-https.service` — только после разрешения.
