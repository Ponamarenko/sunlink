# Stage 90 — Deploy Premium Web UI (Stage 89) to Production

Дата публикации: **2026-12-04 09:00:42 EET** (backup) / `09:00:47 EET` (копирование).
Commit Stage 89: **`121cde1`** (`Redesign SunLink Web UI as premium monitoring dashboard`).
Production: `https://sunlink.pp.ua:9443/app/`, web root `/opt/sunlink/backend-stage25b1/web/dist/`.

Выполнено по прямому разрешению владельца. **Backend, `.env`, auth, Modbus/polling, Android, systemd, TLS/DNS/firewall не менялись; `sunlink-https.service` не перезапускался.** Статика читается с диска работающим процессом.

## 1. Предварительное состояние

- `main` = `origin/main` = `121cde1`.
- Локальный `web/dist`: 9 файлов; SHA256 зафиксированы (`index.html fc5b239e…`, `src/api.js 720d992a…`, `src/config.js 465ff242…`, `src/dashboard.js 9a76f793…`, `src/format.js 9dd23c49…`, `src/history.js eda822bf…`, `src/main.js 49f57f5e…`, `src/telemetry.js 52be58de…`, `styles.css e1aa8817…`).
- Гигиена сборки: нет localhost/127.0.0.1, нет demo_simulator/demo_backend/fixtures, нет секретов. `data-action="test-connection"` — легитимная кнопка «Перевірити», не тестовые данные. Demo-режим в bundle не активируется — он задаётся только server-side env.
- Production до публикации: сервис `active/running`, PID `18229`, старт `05:21:58 EET` (Stage 87), `NRestarts=0`; `deye_gateway.py` sha `0ac657f1…`; `SUNLINK_API_KEY`/`SUNLINK_CORS_ORIGINS` в env отсутствуют; health `source deye_modbus`, `connection_status true`, `auth_enabled false`.
- Production dist содержал 9 файлов Stage 87; отличались ровно 4 (`api.js` — Stage 88 фикс, `dashboard.js`, `styles.css`, `index.html` — Stage 89 дизайн). Неожиданных состояний не было.

## 2. Backup

`/opt/sunlink/backend-stage25b1/web/dist.stage90-bak-20261204090042` — `cp -a`, 9 файлов. SHA256 всех 9 файлов backup полностью совпали с исходным dist. Backup не удалялся, лежит на сервере.

## 3. Публикация и сверка

Скопировано только содержимое `web/dist/` (9 файлов), выставлены обычные права `a+rX`. SHA256 всех 9 файлов на production **побайтно совпадают** с локальной сборкой Stage 89. Несовпадений не было, rollback не потребовался.

`deye_gateway.py` sha после публикации — `0ac657f1…` (не изменился); `NRestarts=0`, PID `18229`, старт тот же (`05:21:58`) — service **не перезапускался**.

## 4. Проверки после публикации

| Проверка | Результат |
|---|---|
| `GET /app/` (локальный HTTPS) | 200 `text/html`, 516 b, `./styles.css` + `./src/main.js` |
| `GET /app` | 308 → `/app/` |
| 8 JS/CSS ассетов | все 200; размеры: styles.css 12964 b, dashboard.js 28054 b, api.js 5828 b |
| Маркеры Stage 89 в bundle | `data-live`/Energy Flow/Analytics/Diagnostics/All Parameters — 18 вхождений; палитра `#070B14`/`#F5B942` — 3; `fetch.bind(globalThis)` — 1 (Stage 88 не потерян) |
| `/api/health` | 200, `source deye_modbus`, `connection_status true`, **`auth_enabled: false`**, `cors_origins_count 0` |
| `/api/version` | 200 |
| `/api/telemetry/full` | 200; `source deye_modbus`, `sequence 434`, `stale false`, SOC 93 % `active_poll` |
| WS `/ws` без ticket | `HTTP/1.1 101`; `live_data` `sequence 435`, `source deye_modbus`, SOC 93 % `origin active_poll`, timestamp `07:01:02 UTC` |

## 5. Реальный браузер на production

Playwright Chromium 131, `https://sunlink.pp.ua:9443/app/` (валидный TLS, `ignoreHTTPSErrors` не потребовался для контента, но включён для надёжности), desktop 1440×980 и mobile 390×844:

- 9 разделов открываются: Огляд, Energy Flow, Solar, Battery, Grid, Load, Analytics, Diagnostics, All Parameters.
- Источник в шапке — **`deye_modbus`**, SEQ 435/437; **demo-маркеров нет**.
- За 34 с с реальными WS-кадрами счётчик перезаписей `innerHTML` у `#app` остался **0 → 0** на обоих разрешениях — полной перерисовки нет.
- Кнопка «Перевірити»: ошибки `'does not implement interface Window'` нет.
- Ошибок JavaScript и неудачных запросов: **0 / 0**.
- Отображаются реальные значения: PV 315 W, SOC 93 %, PV1 147 W / PV2 92 W / PV3 76 W, Daily Energy 0,4 kWh, імпорт 10 kWh, експорт 0 kWh; Grid/Load — «Недоступно» (не подменяются нулями), history 289 точек, `stale false`.

**Фактические скриншоты** (browser render, не макеты):
`/tmp/opencode/stage90-desktop-overview.png`, `-flow.png`, `-analytics.png`, `-diagnostics.png`, `-parameters.png`,
`/tmp/opencode/stage90-mobile-overview.png`, `-flow.png`, `-analytics.png`, `-diagnostics.png`, `-parameters.png`.

## 6. Наблюдение по качеству опроса (не регрессия Stage 90)

В панели «Якість даних» production-скриншота: `Цикли / помилки 438 / 3`, `error_count 8`, `last_error: reg 184: no response before timeout; reg 108: byte count 2 != 14; reg 96: byte count 2 != 4; reg 70: transaction id 1578 != 1767`. Это фоновые ошибки опроса Modbus за >3 часа работы backend (на момент Stage 87 было 2/0); `polling_state: online`, `stale: false`, sequence растёт, `extended_polling.jobs 4`, `executed [186,108,96,70]`, `errors []`. Backend и polling в Stage 90 не менялись — к публикации статики это отношения не имеет. Отдельно стоит наблюдать за error_count при следующем рестарте.

## 7. Rollback

**Не выполнялся** — все SHA совпали, сервис работает. Backup оставлен:
`rsync -a --delete /opt/sunlink/backend-stage25b1/web/dist.stage90-bak-20261204090042/ /opt/sunlink/backend-stage25b1/web/dist/` (перезапуск службы не требуется).

## 8. Границы и итог

Не менялись: Python/backend, `.env`, API-ключи/auth, Modbus/polling/инвертор, Android, TLS/DNS/firewall/роутер, другие каталоги production; служба не перезапускалась.

**Статус: PASS.** Premium Web UI Stage 89 опубликован на `https://sunlink.pp.ua:9443/app/`; интерфейс показывает живую телеметрию `deye_modbus`, все 9 разделов работают на desktop и mobile, WS не вызывает полной перерисовки, регрессия Stage 88 отсутствует, демонстрационные данные не используются.

## 9. Изменённые файлы

- Prod: только `/opt/sunlink/backend-stage25b1/web/dist/` (9 файлов Stage 89); backup — `web/dist.stage90-bak-20261204090042`.
- Git: только этот отчёт `docs/stages/stage90-premium-web-deployment.md`.
