# Stage 81 — Web Client Browser Acceptance

База: `79b46d5cf88d7f39eac80f381661ab392e07c148` (Stage 80).
Работа только в `sunlink-svitgrid/web/`. Production API для проверок не использовался; negative/load tests against production не выполнялись.

## 1. Доступные инструменты браузера

- `firefox 153.5.1esr` присутствует, но `firefox --headless --screenshot` завершается с `RenderCompositorSWGL failed mapping default framebuffer` и не создаёт PNG (пробовались также `LIBGL_ALWAYS_SOFTWARE=1 MOZ_WEBRENDER=0`).
- Инструмента browser automation (Playwright/Puppeteer/OpenChamber web) в окружении нет; новых зависимостей не добавлялось.
- Поэтому **браузерная приёмка не объявляется пройденной**. Выполнены доступные DOM-level acceptance-тесты в Node, локальный HTTP smoke и статическая сборка.

## 2. Реально проверенные сценарии (Node DOM + HTTP)

| Сценарий | Проверка | Результат |
|---|---|---|
| Initial REST snapshot → UI | `Dashboard.setState({full})` с test fixture; presence PV/SOC metric labels | PASS |
| Переключение вкладок | `setState({tab:'solar'})`, `setState({tab:'battery'})` и проверка панелей | PASS |
| REST данные vs null | `null` → «—», реальный `0` → «0» и badge confirmed | PASS |
| carried_over | последнее значение остаётся, статус «Оновлюється» | PASS |
| stale | статус «Дані застаріли», значение не стирается | PASS |
| Неполный WS кадр |ранее  REST-поля `pv.total_power`, `grid.import_energy` сохраняются | PASS |
| Grid voltage 75.8 V | статус «Перевіряється», не «Підтверджено» | PASS (after fix) |
| Offline/backend error | `Немає з'єднання`, `REST недоступний`, UI не ломается | PASS |
| WS disconnect/reconnect | fake socket `onclose` → state `reconnecting`; `stop()` очищает timer/socket | PASS |
| CSV | gaps сохраняют timestamp и пустое `value`, `gap=true` | PASS |
| Keyboard | `nextTabIndex` Arrow/Home/End, ARIA/CSSsource- presence | PASS |
| Мобильная адаптивность | CSS media query 720px, `prefers-reduced-motion`, `.table-scroll` в исходниках | PASS (static) |
| Локальный HTTP smoke | `GET /` → 200, ES module bootstrap проверен | PASS |
| Сборка | `dist/` содержит только index/styles/src, без тестов и секретов | PASS |

## 3. Найденный дефект и исправление

В `fieldStatus()` напряжение сети (`grid.voltage_l1`, reg 150) при `model_compatible` получало badge «Сумісне з моделлю». Это неэтого  достаточно честно для значения 75.8 В при ожидаемых ~231.7 В. Добавлен `isUnverifiedField(path)`; для `grid.voltage_l1` UI показывает **«Перевіряється»** с warning-tone и не выдаёт число как подтверждённое. Existing flow semantics Stage 79 не изменены.

Файлы: `web/src/format.js`, `web/src/dashboard.js` (передача path в `valueCell`), `web/tests/acceptance.test.js` (новый, 8 тестов).

## 4. Не проверено в браузере

- Визуальный рендеринг при ширинах 360/390/430/1280 px и absence horizontal overflow.
- Реальный initial load с JS console (нет браузерного driver).
- Фактический reconnect timing UI и offline behavior в живой странице.
- Реальное скачивание CSV через Blob (проверено только содержимое `toCsv`).
- Клавиатурный обход фокусом в реальном DOM (проверена логика `nextTabIndex`, не порядок фокуса браузера).
- Settings dialog и смена backend URL во время активного запроса в реальном UI.

Эти сценарии не засчитаны как успешные.

## 5. Тесты и сборка

- `cd web && npm test` — **37/37 PASS** (Stage 80: 29/29; +8 acceptance).
- `cd web && npm run build` — BUILD OK; `dist/` из 9 production-файлов, после проверки удалён.
- `node --check` всех JS — SYNTAX_OK.
- Локальный HTTP smoke — `index:200`.

## 6. Git и границы

Изменены только:
- `web/src/format.js`
- `web/src/dashboard.js`
- `web/tests/acceptance.test.js` (новый)
- `docs/stages/stage81-web-browser-acceptance.md` (этот отчёт)

Backend, Android, production, `.env`, feature flags, Modbus, инвертор, Ebyte, MikroTik, TLS/DNS не менялись. FC06/FC16 и реальные Modbus-запросы не выполнялись. APK/Release не публиковались; web не разворачивался. `мобильное приложение.txt` сохранён.

Commit Stage 81 создаётся после отчёта; hash сообщается в финальном ответе.
