# Stage 77 — SunLink Web Client (first working vertical slice)

База: `13c49f6525bda026a005510a7eae7c2b98299bb1` (Stage 76).
Работа только в репозитории. Production, backend, `.env`, feature flags, Modbus, инвертор, Ebyte, MikroTik, TLS/DNS не изменялись. APK и Release не публиковались.

## 1. Выбор стека

Выбран **vanilla ES modules + CSS + Node built-in `node:test`**, без npm-зависимостей.

Обоснование:
- в репозитории не было JS-тулчейна или `package.json`; Android использует Gradle, backend — Python/FastAPI;
- добавление React/Vite ради первого экрана создало бы новый lockfile и dependency tree, усложнив воспроизводимость и офлайн-проверки;
- статические ES-модули запускаются штатным `python3 -m http.server`, тестируются в Node 24 (`node --test`) и собираются копированием в `dist/`.

## 2. Реализованные экраны и функции

| Раздел | Что отображается |
|---|---|
| Header | источник, sequence, время снимка, статус подключения/свежести, кнопка настроек |
| Overview | центральная схема PV → інвертор → батарея/дом/мережа, 6 ключевых метрик, gap-aware график истории PV |
| Solar | PV1/2/3 voltage/current/power, total power, daily/total energy |
| Battery | SOC, voltage, current, power, temperature, daily/total charge/discharge |
| Grid | voltage L1, frequency, power, current L1, daily import/export |
| Load | power, voltage, frequency |
| Inverter | DC/AC temperature, active power, operating state |
| Settings | backend URL, необязательный API key; localStorage/sessionStorage |

Адаптив: CSS grid/flex с breakpoint 720 px, горизонтально прокручиваемые вкладки, карточки перестраиваются в одну колонку на телефоне. Premium-стиль — тёмная палитра, мягкие градиенты, карточки с радиусами и badge-индикаторами.

Алгоритм данных:
1. `GET /api/telemetry/full` + `GET /api/telemetry/quality` — initial state.
2. `WS /ws` — один socket на страницу; `applyWsFrame()` вливает только пришедшие параметры в full-модель, не затирая отсутствующие.
3. `GET /api/history/series?parameter=pv_total_power&period=...` — реальная история; график разрывается на `gap=true`/`value=null`.
4. Reconnect с backoff 1→30 с; во время reconnect показывается «Дані застаріли», а последнее значение остаётся на экране.

Состояния значения: `Підтверджено`, `Оновлюється` (carried_over), `Дані застаріли`, `Недоступно`. `null` → «—», реальный `0` показывается как `0`.

## 3. Фактически использованные API и авторизация

- `GET /api/telemetry/full` — snapshot; поля `categories`, `stale`, `sequence`, `connection_status`.
- `GET /api/telemetry/quality` — `last_success`, `last_error`, `error_count`, `last_cycle_ms`, `cycles`, `failed_cycles`, `polling_state`.
- `GET /api/history/series?parameter=pv_total_power&period=24h|7d|30d` — проверен read-only: endpoint возвращает `points[]` с `timestamp`, `value`, `gap`, `samples`, а также `available_points`/`missing_points`/`unit`.
- `WS /ws` — `type=live_data`, `data` (плоские parameter→measurement), `status`, `sequence`.

**Авторизация:** текущий backend авторизации не требует (read-only CORS `*`). Web-клиент поддерживает необязательный заголовок `X-API-Key` для будущих версий backend и хранит ключ только в `sessionStorage`. Изменений backend и CORS не было.

Не использовались `/api/live/raw`, `/registers` и Modbus-эндпоинты: один канонический путь full+WS исключает дублирующие трактовки полей.

## 4. Ограничения данных

- Grid voltage (reg 150) остаётся неподтверждённым: в web не выдаётся как достоверное.
- Load power, grid power/frequency/current, battery current/power/temperature остаются недоступными из-за конфликтов Stage 62/64/76.
- Battery voltage отображается только если backend реально отдаёт поле (в production flag `SUNLINK_TELEMETRY_BATTERY=false`).
- История доступна и используется; если запрос падает — показывается «Історія недоступна», а не фиктивный график.
- Web не инициирует Modbus-чтения и не меняет production polling.

## 5. Изменённые файлы

1. `web/index.html` — SPA shell
2. `web/styles.css` — адаптивная premium-тема
3. `web/package.json` — npm-скрипты без зависимостей
4. `web/src/config.js` — base URL / localStorage
5. `web/src/api.js` — REST + WS с reconnect/backoff
6. `web/src/telemetry.js` — WS→full merge, freshness, diagram values
7. `web/src/format.js` — null/zero/status formatting
8. `web/src/history.js` — gap-aware series и SVG paths
9. `web/src/dashboard.js` — UI, вкладки, панели, график, настройки
10. `web/src/main.js` — bootstrap
11. `web/scripts/build.js` — копирование в `dist/`
12. `web/tests/*.test.js` — 4 файла, 14 тестов
13. `web/README.md` — локальный запуск и сборка
14. `docs/stages/stage77-web-client.md` — этот отчёт

## 6. Тесты и проверки

- `cd web && npm test` — **14/14 PASS** (node:test): merge WS без потери полей, carried_over ≠ stale, null/zero, статусы, разрывы истории, SVG paths, REST URLs/заголовок API key, WS URL, localStorage.
- `cd web && npm run build` — **BUILD OK**, создаёт `dist/` из 9 файлов (после проверки `dist/` удалён, в Git не добавлялся).
- `node --check` для всех JS-файлов — **SYNTAX_OK**.
- Python backend suite (без изменений): **486/486 PASS**.
- Android-код и контракты не изменялись; веб использует те же REST/WS json-ключи, что и Android `TelemetryFullDto`/`WsMeasurementDto`.

Paparazzi-эталоны не перезаписывались.

## 7. Команды локального запуска

```bash
cd sunlink-svitgrid/web
npm start     # http://127.0.0.1:4173/
npm test
npm run build # dist/
```

## 8. Безопасность и Git

Production API читался только read-only для проверки контрактов (`/api/telemetry/full`, `/api/telemetry/quality`, `/api/history/series`). Никаких изменений backend, `.env`, systemd, SQLite, feature flags, Modbus, инвертора, Ebyte или сети. FC06/FC16 и реальные запросы к инвертору не выполнялись. Web на production не разворачивался. APK и GitHub Release не публиковались. Пользовательский файл `мобильное приложение.txt` сохранён.

Commit Stage 77 создаётся после отчёта; hash сообщается в финальном ответе.
