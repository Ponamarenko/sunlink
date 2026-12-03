# Stage 80 — Web Client Security & Acceptance Audit

База: `db7f11283fb683d61fab4468cd0ef4e6c96ae429` (Stage 79).
Работа только в `sunlink-svitgrid/web/`. Production API для проверок не использовался. Backend, Android, `.env`, systemd, TLS/DNS, SQLite, feature flags, Modbus, инвертор и сеть не изменялись.

## 1. Аудитдинамических данных → DOM

Все внешние строки проходят через `escapeHtml()` (`& < > " '`) перед `innerHTML`: `source`, `sequence`, `timestamp`, `normalized_value`-форматирование, `unit`, `confidence`, `quality`, `last_error`, `history.parameter`, `history.period`, `interval`, `available/missing_points`, axis labels, URL в footer и value атрибутах настроек. Тест подменяет `<script>`, `<img onerror=...>` в `full.source`, `quality.last_error`, `history.parameter` и `historyError` и проверяет, что в DOM не попадают живые теги.

`data-tab`, `data-series`, `aria-*` используют статические идентификаторы; SVG `path d` строится из чисел. Внешние value в атрибуты экранируются.

## 2. URL и API key

- `parseBaseUrl()` допускает только `http(s)://host[:port]`: пустое значение, `ftp:`, credentials (`user:pass@`), query, hash и path отклоняются.
- `toWsUrl()` выбрасывает ошибку для невалидного адреса; `http→ws`, `https→wss`, путь всегда `/ws`.
- `ApiClient.request()` отклоняет запрос при пустом base URL; ключ передаётся только в заголовке `X-API-Key`, никогда не в URL или тексте ошибки `HTTP <status> for <path>`.
- Смена адреса во время запросов защищена generation counter в `main.js`: старые async-ответы и WS-кадры не меняют новый UI.
- Ключ хранится в `sessionStorage` (до закрытия вкладки), backend URL — в `localStorage`. Кнопка «Очистити ключ» удаляет ключ из storage и из будущих REST-запросов (проверено тестом: следующий запрос не содержит заголовка).

## 3. Внешние зависимости и сборка

- `index.html` не содержит внешних скриптов, стилей, шрифтов, изображений или аналитики; модули загружаются только с локального origin.
- `scripts/build.js` копирует только `index.html`, `styles.css`, `src/`. Проверено вручную: `dist/` содержит 9 файлов, без `tests/`, fixtures, `.env`, ключей. `dist/` удалён после проверки и не закоммичен.
- Автоматический тест проверяет отсутствие внешних `script/link` и аналитики в HTML, а также состав build script.

## 4. Acceptance-проверки

Автоматически (Node `node:test`): XSS, URL validation, API key не в URL/ошибке, clear key, статическая сборка, arrow-key/Home/End навигация вкладок, плюс все предыдущие контракты REST/WS, merge, stale/carried_over/null/zero, история CSV/gap.

Локальный HTTP smoke: `GET /` → 200, `GET /src/main.js` → 200, `type="module"` и bootstrap present.

**Не проверено в браузере:** реальный рендеринг initial load, визуальный offline/backend-error, WS reconnect тайминги с UI, mobile layout на устройстве, фактический CSV download через Blob. В окружении нет доступного браузерного automation-инструмента без добавления зависимостей; эти сценарии честно остаются непроверенными.

## 5. Доступность/поведение клавиатуры

Добавлена циклическая навигация вкладок `ArrowLeft/ArrowRight/Home/End` с `focus()+click()`. Ранее реализованные skip-link, ARIA-роли, `aria-pressed`, видимый focus и mobile overflow сохранены. Semantics потоков Stage 79 не менялась.

## 6. Изменённые файлы

1. `web/src/config.js` — строгий `parseBaseUrl`, `isValidBaseUrl`, `saveBaseUrl` с ошибкой.
2. `web/src/api.js` — отклонение invalid URL, защита request/connect, WS URL via parser.
3. `web/src/dashboard.js` — `escapeHtml` экспорт, `nextTabIndex`, clear-key button, arrow-key handlers.
4. `web/src/main.js` — clear key из storage/headers, обработка invalid URL без утечки сообщений.
5. `web/README.md` — безопасность, storage модель, команды, ограничения.
6. `web/tests/security.test.js` — новый, 5 тестов.
7. `docs/stages/stage80-web-security-acceptance.md` — этот отчёт.

## 7. Тесты и проверки

- `cd web && npm test` — **29/29 PASS** (Stage 79: 24/24; +5 security).
- `cd web && npm run build` — BUILD OK, contents проверены, `dist/` удалён.
- `node --check` всех JS — SYNTAX_OK.
- HTTP smoke — 200/200, MODULE_OK, BOOTSTRAP_OK.
- Backend не менялся; Paparazzi/Android не затронуты.

## 8. Ограничения и подтверждение границ

Production API/сервер не использовались; состояние сервера не менялось. FC06/FC16 и реальные Modbus-запросы не выполнялись. Второй клиент poller не создавался. APK/Release не публиковались. Web на production не разворачивался. `мобильное приложение.txt` сохранён.

Commit Stage 80 создаётся после отчёта; hash сообщается в финальном ответе.
