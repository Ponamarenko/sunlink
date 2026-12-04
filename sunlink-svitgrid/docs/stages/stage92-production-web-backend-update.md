# Stage 92 — Production Update: Web + Backend (Stage 91)

Дата: 2026-12-04. Commit Stage 91: **`98dcb72`** (`Complete telemetry visibility and fix stale Modbus replies`). Deployment выполнен после **явного подтверждения владельца** (получено в ходе Stage 92). Production: Debian `sunlink`, `/opt/sunlink/backend-stage25b1`, `sunlink-https.service`, `https://sunlink.pp.ua:9443/app/`.

## 1. Предварительные проверки

- `main` = `origin/main` = `98dcb72`; состояние до deploy: сервис `active/running`, PID `18229`, старт `05:21:58`, `NRestarts=0`, один процесс, `auth_enabled: false`, `cors_origins_count: 0`, источник `deye_modbus`.
- Diff Stage 91 по backend — **только** `modbus/modbus_tcp_transport.py`; в diff нет FC06/FC16, write-запросов, изменений `config.yaml`, регистров, расписания, `.env`, feature flags.
- Retry ограничен `StaleReplyError` (несовпадение transaction id / byte count устаревшего ответа Ebyte): ровно **1** повтор на новом TCP-соединении с новым TID. `ModbusTimeout`, `ModbusDisconnect`, protocol/unit/function errors не ретрайтся — подтверждено юнит-тестами (35/35 в `test_stage20_polling_engine`).
- Web build Stage 91: 10 файлов, `src/parameters.js` присутствует; demo-ссылок в bundle нет; demo задаётся только server-side env и на production не включался.
- REST/WS контракты, `api.js` и `deye_gateway.py` в Stage 91 не менялись; Android-код совместим с тем же API и не требует ключа.
- Тесты до deploy: backend **509/509**, Web **63/63**.

## 2. Backup (до изменений)

Созданы `2026-12-04 09:35:59 EET`, уникальная метка `20261204093559`:
- `/opt/sunlink/backend-stage25b1.stage92-bak-20261204093559` — 69 `.py`, `cmp` транспорта идентичен;
- `/opt/sunlink/backend-stage25b1/web/dist.stage92-bak-20261204093559` — 9 файлов, SHA256 совпали с исходным dist;
- `/etc/sunlink/sunlink-https.env.stage92-bak-20261204093559` — 0600, `cmp` идентичен.

## 3. Изменённые production-файлы

| Файл | SHA256 после deploy |
|---|---|
| `/opt/sunlink/backend-stage25b1/modbus/modbus_tcp_transport.py` | `f3ba125bf2bca540ebe5da42732a828e87baa29a9a40fd3783e5167cb1f00cde` |
| `/opt/sunlink/backend-stage25b1/web/dist/` — 10 файлов | `index.html fc5b239e…`, `styles.css 89517a77…`, `src/api.js 720d992a…`, `config.js 465ff242…`, `dashboard.js 2d46a758…`, `format.js 9dd23c49…`, `history.js eda822bf…`, `main.js 49f57f5e…`, `parameters.js a1eadeea…`, `telemetry.js 52be58de…` |

Все 10 SHA256 на production совпали с локальной сборкой Stage 91. Другие backend-файлы, `services/`, `api_auth.py`, `deye_gateway.py`, `.env`, systemd, TLS/DNS/firewall — без изменений. Backup не удалялись.

## 4. Проверки до перезапуска

- `py_compile` транспорта в `/opt/sunlink/venv` — OK.
- diff против backup: 4 удалённых (заменённые докстринги) / 52 добавленных строки, только Stage 91; остальные файлы backend идентичны.
- Импорт и retry-логика в production venv на синтетических сокетах (без обращения к Modbus): stale `byte count 2` при чтении 7 регистров → восстановление, счётчики `{'requests': 2, 'stale_reply_discards': 1, 'stale_reply_retries': 1, 'stale_reply_recovered': 1}`; два stale ответа подряд → `StaleReplyError` сохранён, `discards=2, retries=1, recovered=0`. **Timeout/disconnect не ретрайтся.**

## 5. Перезапуск

Только `sunlink-https.service`, `2026-12-04 09:38:43 EET` (команда), новый процесс стартовал `09:38:58` — старый PID не уложился в `TimeoutStopSec=15s` (как в Stage 87), systemd убил его и поднял новый. После: `ActiveState=active`, `SubState=running`, `NRestarts=0`, PID `18953`, один процесс. В журнале: `Production pipeline attached: deye_modbus, registers=[184]`, `Stage 65 groups attached to existing poller: [186, 108, 96, 70]` — владелец Modbus и расписание прежние. Traceback/ImportError — 0; 401/403 — 0.

## 6. REST / WS / браузер на production

- `/app/` → 200 `text/html`, 516 b (`./styles.css`, `./src/main.js`); `/app` → 308; **все 10 ресурсов** (включая новый `src/parameters.js`) → 200; маркеры Stage 91 в раздаче: `PARAMETER_GROUPS/STATUS_LABELS/catalogRows` ×10, `fetch.bind(globalThis)` ×1.
- `/api/health` → 200: `status ok`, `source deye_modbus`, `connection_status true`, **`auth_enabled: false`**, `cors_origins_count 0`. `/api/version` → 200. `/api/telemetry/full` → 200: `sequence 1→9→13`, `stale false`, реальные значения (PV1 303.3 V / 1.0 A / 313 W, `battery_soc 92 % origin active_poll`).
- `/api/telemetry/quality`: `cycles 13`, `failed_cycles 0`, `polling_state online`, `stale false`, `extended_polling.jobs 4`, `executed [186,108,96,70]`.
- WS `/ws` без ticket → `HTTP/1.1 101`, `live_data` `sequence 1`, `source deye_modbus`, SOC 92 % `active_poll`, `pv_total_power 652 W`.
- Реальный браузер (Playwright Chromium 131), production URL, desktop 1440×980 и mobile 390×844: 9 разделов; All Parameters — **23 строки** в момент проверки (26 наблюдалось в Stage 91, когда extended-поллинг заполнил больше полей — счётчик зависит от реальных значений, отсутствующие не подставляются нулями); 10 категорийных кнопок; поиск `soc` → 1 строка; фильтр Solar → 10; источник `deye_modbus`, demo-маркеров **нет**; за 35 с с WS-кадрами перезаписей `innerHTML` `#app` **0 → 0**; JS-ошибок и неудачных запросов **0**.
  Скриншоты: `/tmp/opencode/stage92-desktop-all-parameters.png`, `/tmp/opencode/stage92-mobile-all-parameters.png`.

## 7. Modbus: ошибки и счётчики после deploy

- Сразу после рестарта зафиксировано **2 события** (`error_count 2`, не растёт): `reg 108/96/70: connection closed before response`. Это `ModbusDisconnect` при переподключении Ebyte после остановки старого процесса; транспорт **не ретраит** disconnect — к изменённому retry отношения не имеет.
- `last_error` с тех пор не менялся; к 13-му циклу `failed_cycles 0`, `cooldown_active=false` у всех блоков, все блоки снова успешны.
- Stale-reply счётчики (`stale_reply_discards/retries/recovered`) являются атрибутами транспорта и **не выставлены в REST**; на живом процессе они недоступны без изменения backend. Проверены на production venv синтетическими ответами (§4): 1 discard / 1 retry / 1 recovery, а также сохранение ошибки при двух stale подряд. Прошлые production-симптомы (`_transaction id 1578 != 1767_`, `byte count 2 != 14`) теперь обрабатываются одним повтором, а не отравляют snapshot.
- Дублирующих запросов нет: `attempts` блоков 108/96/70 = 9 при `cycles = 13` (≤ циклов, часть циклов пропущена cooldown'ом после disconnect), у блока 186 `attempts = cycles = 13`. Нагрузка на Modbus не выросла; второй клиент/poller не создавался.

## 8. Android

APK Stage 91 на месте: `/tmp/opencode/stage91/sunlink-stage91-debug.apk`, SHA-256 `aa36a330a1456c179a30a83d933dd0528e2e704ad105d66309a46bfca4ffb009`. Не публиковался в Release, на устройство не ставился (отдельное разрешение не требуется по заданию). Android-код использует те же REST/WS контракты и работает без API key — `auth_enabled: false` на production подтверждён, 0×401/403 в журнале.

## 9. Rollback

**Не потребовался.** Команды на случай отката (бэкапы на месте):
```
rsync -a --delete --exclude=web /opt/sunlink/backend-stage25b1.stage92-bak-20261204093559/ /opt/sunlink/backend-stage25b1/
rsync -a --delete /opt/sunlink/backend-stage25b1/web/dist.stage92-bak-20261204093559/ /opt/sunlink/backend-stage25b1/web/dist/
cp -a /etc/sunlink/sunlink-https.env.stage92-bak-20261204093559 /etc/sunlink/sunlink-https.env
systemctl restart sunlink-https.service
```

## 10. Границы и итог

Не менялись: `.env`, API-ключи/auth, Android на устройстве, инвертор и его регистры (никаких FC06/FC16), Ebyte/MikroTik, TLS/DNS/firewall, feature flags, расписание polling и единственный владелец Modbus. GitHub Release не создавался.

**Статус: PASS (с оговоркой §7).** Реальные production-данные `deye_modbus` проверены по REST, WS и в браузере; сервис стабилен, sequence растёт, авторизация выключена, All Parameters и Premium Dashboard работают на desktop/mobile. Два переходных `connection closed` после рестарта зафиксированы и не растут; счётчики stale-reply проверены в production venv, но не выставлены наружу. Сборка и исходники в `main` (commit `98dcb72`); этот отчёт — отдельный коммит Stage 92.
