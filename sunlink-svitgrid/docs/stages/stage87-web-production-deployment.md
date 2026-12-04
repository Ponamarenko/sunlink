# Stage 87 — Deploy SunLink Web UI to Production

Дата: 2026-12-04. База: `2d90a47` (Stage 86). Production: Debian `sunlink`, `/opt/sunlink/backend-stage25b1`, `sunlink-https.service`. Разрешение владельца на backup, копирование Web UI, обновление backend (только Stage 86) и перезапуск сервиса — получено.

**Авторизация не включалась** (`SUNLINK_API_KEY` отсутствует). `SUNLINK_CORS_ORIGINS` не задавался (same-origin в CORS не нуждается). Modbus-записей, изменений polling/флагов/TLS/DNS/firewall, APK и Release не было.

## 1. Исходное состояние (до изменений)

- `main` = `origin/main` = `2d90a47`. Рабочее дерево чистое (кроме untracked `web/dist`, `мобильное приложение.txt`).
- `sunlink-https.service`: `active/running`, `NRestarts=0`, PID `17877`, старт `2026-12-04 04:55:16 EET` — Stage 85 deploy.
- Backend: Stage 73 + auth-слой Stage 84 из Stage 85 — `api_auth.py` на месте (4291 б), `require_api_key` ×17, `parse_cors_origins`, `consume_ws_ticket`; Stage 86-маркеров (`SUNLINK_WEB_DIST`, `/app`) — 0; Stage 74/75 символов (`battery_voltage_enabled`, `set_battery_voltage_enabled`) — 0 во всех `services/*.py`.
- Env `/etc/sunlink/sunlink-https.env` (0600): `SUNLINK_API_KEY`/`SUNLINK_CORS_ORIGINS` отсутствуют. `/api/health`: `auth_enabled: false`, `cors_origins_count: 0`, `source deye_modbus`, `connection_status true`.
- `web/` на production отсутствовал; `GET /app/` → 404. Свободно 89 ГБ. Предыдущие backup (67/73/85) на месте.
- Неожиданных изменений production и включённой авторизации **не обнаружено** — останавливаться не пришлось.

## 2. Резервное копирование

`2026-12-04 05:20:49 EET`:
- `/opt/sunlink/backend-stage25b1.stage87-bak-20261204052049` — `cp -a`, 69 `.py`; `cmp` `deye_gateway.py` и `api_auth.py` идентичны;
- `/etc/sunlink/sunlink-https.env.stage87-bak-20261204052049` — 0600, `cmp` идентичен.

## 3. Подготовка backend-патча (локально)

Production `deye_gateway.py` **не заменялся файлом из `2d90a47`**. Из `git diff 9081481..2d90a47 -- deye_gateway.py` извлечены 4 ханка Stage 86 (импорты `Path`/`FileResponse`/`JSONResponse`/`RedirectResponse`; блок `web_dist_dir`/`resolve_web_asset`/`_web_file_response`; маршруты `/app`, `/app/`, `/app/{asset_path:path}`; `api_route("/api/{unknown:path}")` в конце файла). `patch --dry-run` на production-файле — чисто (ханк 4 с offset −3, без fuzz). Итог: **+102 / −0 строк**, Stage 84 auth сохранён (`require_api_key` ×17), Stage 75 символов 0. `services/*`, `api_auth.py` не копировались.

## 4. Развёртывание Web UI

`web/dist/` (свежая сборка `npm run build`) → `/opt/sunlink/backend-stage25b1/web/dist/` через `scp -r`. **9 файлов**: `index.html`, `styles.css`, `src/{api,config,dashboard,format,history,main,telemetry}.js`. SHA-256 всех 9 файлов на production совпадают с локальными. Права `0644`/`0755` (сервис работает от root). Проверки: localhost-ссылок 0, тестов/fixtures 0, секретов 0, `node --check` всех JS OK. Default-путь `web_dist_dir()` = `<backend>/web/dist` → `index.html` найден, `SUNLINK_WEB_DIST` не требуется.

## 5. Проверки до перезапуска

- `py_compile` в `/opt/sunlink/venv` — OK.
- Импорт приложения в production venv (копия дерева во временном каталоге, uvicorn замокан, demo-режим): `IMPORT_OK routes=29`; `/app`, `/app/`, `/app/{asset_path:path}` присутствуют; `/api/{unknown:path}` — **последний**; `/ws` есть; `auth_status()` → `auth_enabled: False`. Временный каталог удалён.
- `diff -rq` против backup: изменён только `deye_gateway.py` (+ `web/`), `api_auth.py` и `services/` идентичны; env идентичен; `SUNLINK_API_KEY` в env нет.

## 6. Перезапуск

Только `sunlink-https.service`, `2026-12-04 05:21:43 EET`. Новый процесс PID `18229`, `ActiveState=active`, `SubState=running`, `NRestarts=0`. В журнале: `Production pipeline attached: deye_modbus, registers=[184]`, `Stage 65 groups attached to existing poller: [186, 108, 96, 70]` — тот же poller, те же группы. Traceback/ImportError нет.

**Наблюдение (не ошибка Stage 87):** старый процесс PID 17877 не завершился за `TimeoutStopSec=15s` (`State 'stop-sigterm' timed out. Killing.` → SIGKILL), после чего systemd запустил новый. В Stage 85 процесс, проживший 4 дня без WS-клиентов, остановился мгновенно; PID 17877 прожил 26 минут и держал WS-подписку от проверок Stage 85. На работу нового процесса не влияет; `NRestarts=0`. Отдельно стоит рассмотреть graceful-shutdown WS в backend — вне рамок Stage 87.

## 7. Проверки по HTTPS (локально, `curl -k` только для 127.0.0.1)

| Проверка | Результат |
|---|---|
| `GET /app/` | 200 `text/html; charset=utf-8`, 516 б, `href="./styles.css"`, `src="./src/main.js"` |
| `GET /app` | 308 → `https://127.0.0.1:9443/app/` |
| 8 ассетов `/app/styles.css`, `/app/src/*.js` | все 200, корректные MIME (`text/css`, `text/javascript`), размеры совпадают с репозиторием |
| `/app/../deye_gateway.py`, `/app/src/missing.js`, `/app/.hidden` | 404 / 404 / 404 |
| `/api/health` | 200; `status ok`, `read_only true`, `source deye_modbus`, `connection_status true`, **`auth_enabled: false`**, `cors_origins_count: 0` |
| `/api/version` | 200; `api 2.1.0`, `gateway 2.0.0`, `read-only FC03` |
| `/api/telemetry/full` | 200; `source deye_modbus`, `sequence 2`, `stale false` |
| `/api/telemetry/quality` | 200; `cycles 2`, `failed_cycles 0`, `error_count 0` |
| `/api/does-not-exist` | 404 `application/json` `{"detail":"Not Found"}` |
| `GET /` | JSON как раньше |
| WS `/ws` без ticket | `HTTP/1.1 101 Switching Protocols`; после `subscribe` — `live_data` `sequence 3`, `source deye_modbus`, `connection_status true`, `battery_soc 99.0 %` `origin active_poll`, timestamp `03:22:59 UTC` |

**Публичный адрес** (с этой машины, без `-k`): `https://sunlink.pp.ua:9443/app/` → **200** html; `/app` → 308 → `/app/`; `/app/styles.css`, `/app/src/main.js` → 200; `/api/health` → `auth_enabled false`, `connection_status true`; `/api/telemetry/full` → 200. TLS: `CN=sunlink.pp.ua`, Let's Encrypt, действителен.

## 8. Свежесть и неизменность polling (T+~2 мин)

`full sequence 6`, `stale false`, timestamp `03:24:30 UTC`; `quality sequence 6`, `cycles 6`, `failed_cycles 0`, `error_count 0`, `last_error None`; `extended_polling.jobs 4`, `executed [186, 108, 96, 70]`, `errors []` — тот же набор заданий, что в Stage 73/85. Последовательность REST `2` → WS `3` → `6` за ~2 минуты ≈ 30 с/цикл — расписание не менялось.

Env: `SUNLINK_PHYSICAL_POLL_INTERVAL=30`, `SUNLINK_EXTENDED_POLLING=false`, `SUNLINK_EXTENDED_JOBS_PER_CYCLE=4`, `SUNLINK_TELEMETRY_PV/GRID/ENERGY=true`, `SUNLINK_TELEMETRY_LOAD=false` — идентично backup. Журнал с момента старта: 27 запросов, **0×401/403, 0×5xx**, ошибок нет; `/app`-маршруты: 12×200, 2×308, 3×404 (наши проверки traversal/missing).

Один backend-процесс (`ps` count = 1, PID `18229`); других sunlink/deye/modbus-сервисов нет. FC06/FC16 не выполнялись, второй poller не создавался.

## 9. Android

REST/WS контракты не менялись; auth выключен — старое Android-приложение продолжает работать без API key (0×401/403 в журнале, `/api/telemetry/full` 200 без заголовка). APK не собирался и не публиковался.

## 10. Rollback

**Не потребовался.** Backup оставлены на сервере. Процедура при необходимости: `rsync -a --delete --exclude=web /opt/sunlink/backend-stage25b1.stage87-bak-20261204052049/ /opt/sunlink/backend-stage25b1/ && rm -rf /opt/sunlink/backend-stage25b1/web`, при изменении env — `cp -a /etc/sunlink/sunlink-https.env.stage87-bak-20261204052049 /etc/sunlink/sunlink-https.env`, затем `systemctl restart sunlink-https.service`.

## 11. Изменённые файлы

- Prod: `/opt/sunlink/backend-stage25b1/deye_gateway.py` (Stage 73+84 + 102 строки Stage 86), `/opt/sunlink/backend-stage25b1/web/dist/` (9 файлов, new).
- Git: только этот отчёт `docs/stages/stage87-web-production-deployment.md`.

**Статус: PASS.** Web UI открывается по `https://sunlink.pp.ua:9443/app/`, отдаёт живую телеметрию (`source deye_modbus`, sequence растёт, SOC `active_poll`), auth выключен, polling и единственный Modbus owner не изменены, запрещённых действий не было.
