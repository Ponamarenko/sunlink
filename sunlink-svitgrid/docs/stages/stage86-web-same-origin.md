# Stage 86 — SunLink Web UI: same-origin production readiness

База: `9081481` (Stage 85). **Production не менялся**: файлы на сервер не копировались, `sunlink-https.service` не перезапускался, `.env`/systemd/TLS/DNS/firewall/polling/feature flags/Modbus не трогались. API auth не включался, APK не собирался.

## 1. Фактическая архитектура (до изменений)

- **Backend** (`server/deye_gateway.py`, FastAPI 0.104 на production): только JSON. `GET /` → `{"message":"Deye Gateway API","version":"2.0.0"}`. Статики, `StaticFiles`, шаблонов, HTML-маршрутов **не было вообще**. 21 маршрут + `WS /ws`; 15 GET защищены `require_api_key` (Stage 84), `/`, `/api/health`, `/api/version` открыты. Один процесс, два listener'а (HTTP 8800 + HTTPS 9443, `listener_config.run_listeners`).
- **Web** (`web/`, vanilla ES modules, без сборщика): `index.html` → `./styles.css`, `./src/main.js`. `ApiClient` хранит абсолютный origin; REST = `${origin}/api/...`; `toWsUrl()` → `wss://<host>/ws`. `parseBaseUrl` принимает только `http(s)://host[:port]` без path. Default был зашит: `https://sunlink.pp.ua:9443`.
- `web/dist` на сервере **отсутствовал** (Stage 85 его не копировал) — ТЗ верно не предполагало обратного.
- Вывод: клиент уже origin-based, поэтому same-origin раздача не требует менять REST/WS контракты — достаточно (а) отдавать `dist` с `/app` и (б) брать `location.origin` как default.

## 2. Реализация same-origin

### Backend — `server/deye_gateway.py`

| Что | Детали |
|---|---|
| `GET /app` | `308` → `/app/`. Обязательно: `index.html` ссылается на `./styles.css`, без trailing slash браузер разрешил бы их в `/styles.css`. |
| `GET /app/` | `index.html` из `web/dist`, `text/html; charset=utf-8`, `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`. Если `dist` нет → JSON `503 {"detail":"Web UI is not installed on this backend"}` (не HTML, не traceback). |
| `GET /app/{asset_path:path}` | Файл из `dist` с известным расширением (html/css/js/mjs/json/svg/png/ico/webmanifest/txt/map). `resolve_web_asset()`: отклоняет `..`, абсолютные пути, `\`, NUL, скрытые файлы; `resolve(strict=True)` + проверка, что файл внутри `dist`; только regular file. Промах по файлу с расширением → JSON `404`. Путь без расширения (`/app/settings`) → `index.html` (SPA fallback). |
| `api_route("/api/{unknown:path}")` | Зарегистрирован **последним** (Starlette матчит в порядке регистрации): неизвестные `/api/*` → JSON `404 {"detail":"Not Found"}`, никогда HTML. Реальные `/api/*` не затронуты (тест). |
| Каталог | `SUNLINK_WEB_DIST`, по умолчанию `<каталог deye_gateway.py>/web/dist`. Абсолютный путь наружу не раскрывается. |

Не создавался второй сервер/service/mount. `StaticFiles` намеренно не использован: `mount("/app")` перехватил бы и `/app/../`, а html-режим отдаёт HTML на любой промах.

### Web — `web/src/config.js`

`sameOriginBaseUrl()` / `defaultBaseUrl()`: default = `location.origin`, если протокол `http(s)` и origin не opaque. `loadBaseUrl(storage, locationLike)`: сохранённый пользователем URL → иначе `location.origin` → иначе `DEFAULT_BASE_URL`. REST и WS идут на тот же host автоматически (`wss://` при HTTPS). Найден и исправлен баг: `parseBaseUrl("null")` превращал opaque origin (`file://`) в `https://null` — теперь явный reject.

`index.html`, `dashboard.js`, `api.js`, `telemetry.js`, `history.js`, `main.js` **не менялись** — интерфейс Stage 84 сохранён, дизайн не переписывался.

## 3. Безопасность

- Секретов в сборке нет (`grep` по `dist`: 0 совпадений `api_key=…`). API key — только в `X-API-Key`/`sessionStorage`, в URL не попадает (тест Stage 83 + новый Stage 86).
- Stage 83 ticket-механизм не тронут; `/ws` по-прежнему `consume_ws_ticket` → при auth off пускает без ticket.
- Production auth не включался (`auth_enabled: false` во всех прогонах).
- CORS не менялся: allowlist Stage 84, `*` не возвращается (тест `test_cors_is_unchanged_by_web_app`).
- Заголовки только добавлены (`nosniff`, `no-cache`); CSP не вводился и не ослаблялся.
- Traversal/hidden-файлы: 5 вариантов путей → 404/400, содержимое не утекает (тест).

## 4. Проверка функций Web UI

UI-логика Stage 84 не менялась; покрытие существующими тестами (все проходят):

| Функция | Тесты |
|---|---|
| Dashboard SOC + потоки энергии | `acceptance.test.js` (потоки, анимация), `telemetry.test.js` |
| PV1/PV2/PV3, Battery, Grid, Load | `acceptance.test.js`, `contract.test.js` (реальные fixtures) |
| daily/total energy | `contract.test.js`, `history.test.js` |
| freshness / stale / carried-over | `format.test.js`, `acceptance.test.js` («stale and carried values never animate a flow») |
| история и графики | `history.test.js`, `flow.test.js` |
| настройки подключения + API key | `auth.test.js`, `api.test.js` |
| WS reconnect | `api.test.js` (connect/reconnect/unauthorized) |
| null / unknown → «—» / «Недоступно» | `format.test.js` («null is not rendered as zero»), `acceptance.test.js` |

Фиктивные показатели не подставлялись: contract-тесты используют capture-fixtures, e2e — реальный backend.

## 5. Сборка и тесты

| Набор | Результат |
|---|---|
| Web `npm test` | **53/53** (было 50; +3 same-origin) |
| Backend `unittest discover` | **507/507** (было 496; +11 `tests/test_stage86_web_app.py`) |
| `npm run build` | OK → `web/dist` (9 файлов) |
| `node --check` всех `src/*.js`, `scripts/build.js`, `tests/*.test.js` | OK |
| `dist`: ссылки на localhost/абсолютные URL | 0 |
| `dist`: тесты/fixtures/секреты | отсутствуют |

**E2E на реальном бандле** (локально, demo-режим, HTTP 18800, без Modbus): Node-симуляция браузера с `location.origin=http://127.0.0.1:18800`, импорт **реального `web/dist/src/*`**: default base = origin; WS URL `ws://127.0.0.1:18800/ws`; `GET /api/health` → `auth_enabled false`, `cors_origins_count 0`; `full`/`quality` sequence 3; **WS `101` + кадр `live_data` sequence 3**; `applyWsFrame` merge OK; `GET /api/history/series` → 289 точек. Через `TestClient` с реальным `dist`: `/app` 308, `/app/` 200 html, все 8 ассетов 200 с корректными MIME, `/app/src/missing.js` JSON 404, `/api/nope` JSON 404, `/api/health` 200.

**Ограничение приёмки:** Firefox headless в этом окружении падает `RenderCompositorSWGL failed mapping default framebuffer` после загрузки `/app/` и `./styles.css` (оба 200 — относительный путь подтверждён), до исполнения JS — то же, что в Stage 81. Полноценную визуальную браузерную приёмку заявить не могу; JS-путь проверен e2e выше.

**Нюанс окружения (не баг Stage 86):** в системном Python нет `wsproto`/`websockets`, uvicorn отдаёт `404` на `/ws` — baseline `9081481` ведёт себя так же. На production venv `wsproto 1.3.2` есть (Stage 85: WS `101`). Для локального e2e WS-библиотека ставилась в изолированный venv.

## 6. URL и адреса

- **Интерфейс:** `https://sunlink.pp.ua:9443/app/` (и `/app` → редирект).
- **REST:** `${location.origin}/api/...` → `https://sunlink.pp.ua:9443/api/telemetry/full` и т.д. — тот же origin, CORS не участвует.
- **WS:** `wss://sunlink.pp.ua:9443/ws` (`https` → `wss`, host тот же).
- Сохранённый в Налаштуваннях URL имеет приоритет над origin (можно указать другой backend).

## 7. Изменённые файлы

- `sunlink-svitgrid/server/deye_gateway.py` — импорты (`Path`, `FileResponse/JSONResponse/RedirectResponse`), блок Stage 86 (`web_dist_dir`, `resolve_web_asset`, `_web_file_response`), 4 маршрута (`/app`, `/app/`, `/app/{path}`, `/api/{unknown}` в конце).
- `sunlink-svitgrid/server/tests/test_stage86_web_app.py` — новый, 11 тестов.
- `web/src/config.js` — `sameOriginBaseUrl`, `defaultBaseUrl`, `loadBaseUrl(storage, locationLike)`, reject opaque origin.
- `web/tests/api.test.js` — +3 теста.
- `web/README.md` — раздел same-origin.
- `docs/stages/stage86-web-same-origin.md` — этот отчёт.

## 8. Оставшиеся действия для публикации (не выполнялись)

1. На production: `mkdir -p /opt/sunlink/backend-stage25b1/web && rsync -a web/dist/ /opt/sunlink/backend-stage25b1/web/dist/` (или задать `SUNLINK_WEB_DIST` в env — тогда каталог любой).
2. Развернуть `deye_gateway.py` Stage 86 поверх production (как в Stage 85: auth/CORS-ханки уже там, добавить только Stage 86-блок и маршруты; Stage 74/75 `services/*` по-прежнему не трогать).
3. `/opt/sunlink/venv/bin/python -m py_compile deye_gateway.py`, backup, `systemctl restart sunlink-https.service`.
4. Проверить `curl -k https://127.0.0.1:9443/app/` → 200 html, `/app/styles.css` → 200, `/api/health` → `auth_enabled false`, WS `101`.
5. Открыть `https://sunlink.pp.ua:9443/app/` в браузере. Налаштування → Backend URL оставить пустым/по умолчанию (origin) или ввести явно.
6. Опционально: добавить origin в `SUNLINK_CORS_ORIGINS` нужно **только** если Web UI будет открываться с другого origin; same-origin в CORS не нуждается.

**Статус: READY (repo-only).** Production не менялся.

## 9. Rollback

Не требуется (production не трогался). Для репозитория — `git revert` commit Stage 86.
