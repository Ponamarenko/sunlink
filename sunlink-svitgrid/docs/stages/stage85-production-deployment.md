# Stage 85 — Production Deployment of Stage 84 (auth off)

Дата: 2026-12-04. Целевой commit: `7ac3374` (`Implement unified Android and Web API authentication`).
Production: Debian host `sunlink`, `/opt/sunlink/backend-stage25b1`, `sunlink-https.service`.
**Авторизация на production НЕ включалась.** `SUNLINK_API_KEY` не задавался и не генерировался. Web UI, APK, Release не разворачивались и не публиковались.

## 1. Фактическое исходное состояние (до изменений)

- `main` = `7ac3374`, целевой commit присутствует локально и в `origin/main`.
- SSH `root@192.168.25.20`, hostname `sunlink`, время `2026-12-04 04:52 EET`.
- `sunlink-https.service`: `active/running`, `NRestarts=0`, запущен `Mon 2026-11-30 13:29:24 EET` — это deploy Stage 73 (commit `7eee919`). WorkingDirectory `/opt/sunlink/backend-stage25b1`, EnvironmentFile `/etc/sunlink/sunlink-https.env` (0600), ExecStart `/opt/sunlink/venv/bin/python deye_gateway.py`.
- Один backend-процесс PID `14250`. Маркеры Stage 72 (`BLOCK_SPECS`, `error_cooldown_seconds`) присутствуют; `api_auth.py` отсутствовал; `require_api_key`/`ws-ticket` в коде не было.
- CORS до deploy: `allow_origins=["*"]`, `allow_credentials=True`, `allow_methods=["*"]`, `allow_headers=["*"]`.
- Env: 20 переменных (имена: `SUNLINK_DATA_SOURCE`, `SUNLINK_ENABLE_MODBUS`, `SUNLINK_EXTENDED_*`, `SUNLINK_HTTP*`, `SUNLINK_MODBUS_*`, `SUNLINK_PHYSICAL_POLL_INTERVAL`, `SUNLINK_TELEMETRY_*`, `SUNLINK_TLS_*`). `SUNLINK_API_KEY` и `SUNLINK_CORS_ORIGINS` **отсутствуют** — неожиданной конфигурации авторизации нет, останавливаться не пришлось.
- `/api/health`: `status ok, read_only true, source deye_modbus, connection_status true`. `/api/version`: `api 2.1.0, gateway 2.0.0, read-only FC03`.
- Свободно 89 ГБ. Предыдущие backup Stage 67/73 на месте.

## 2. Важное расхождение с ТЗ и принятое решение

`git diff 7eee919..7ac3374` по backend содержит 4 файла: `api_auth.py` (new), `deye_gateway.py`, `services/deye_polling_service.py`, `services/stage65_activation.py`. Последние два — это Stage 74/75 (battery voltage, merged FC03 183-184, перенос активных значений), т.е. **polling-логика, которую Stage 85 запрещает менять**. Кроме того, `deye_gateway.py@7ac3374` импортирует `battery_voltage_enabled` и вызывает `poller.set_battery_voltage_enabled()` — символов, которых на production нет. Заливка `deye_gateway.py` из commit «как есть» привела бы к `ImportError` при старте.

Решение: развёрнут **auth/CORS-слой Stage 84 поверх фактического production-кода**:
- `api_auth.py` — из `7ac3374` без изменений (sha256 `a70db595…bd55a5`, совпадает с репозиторием);
- `deye_gateway.py` — production-версия Stage 73 + 19 ханков Stage 84 (auth/CORS), ханк `@@ -1075` (Stage 75 battery voltage) исключён. Проверено: `grep -c battery_voltage_enabled` = 0 в залитом файле.

`services/*` не копировались — polling, расписание, feature flags, регистры остались прежними.

## 3. Резервное копирование

Создано `2026-12-04 04:54:47 EET` (предыдущие копии не тронуты):
- `/opt/sunlink/backend-stage25b1.stage85-bak-20261204045447` — полная копия (`cp -a`, 68 `.py`, `cmp` gateway идентичен);
- `/etc/sunlink/sunlink-https.env.stage85-bak-20261204045447` — режим `0600`, `cmp` идентичен, содержимое не выводилось.

## 4. Предварительные проверки (до перезапуска)

- Точная копия production-дерева + оба файла собрана во временном каталоге на production, импорт в `/opt/sunlink/venv` (без запуска сервера, `SUNLINK_DATA_SOURCE=demo`, uvicorn замокан): `IMPORT_OK routes=25`; `auth_status()` → `auth_enabled: False`; `cors_config()` → `cors_origins_count: 0`; `parse_cors_origins("")` и `("*")` → `[]`. Временный каталог удалён.
- После заливки: `py_compile` OK; `diff -rq` против backup показывает только `api_auth.py` (new) и `deye_gateway.py`; env идентичен backup; `SUNLINK_API_KEY`/`SUNLINK_CORS_ORIGINS` в env по-прежнему отсутствуют.

## 5. Перезапуск

Только `sunlink-https.service`, `2026-12-04 04:55:16 EET`. После: `ActiveState=active`, `SubState=running`, `NRestarts=0`, один процесс PID `17877`. В журнале: `Production pipeline attached: deye_modbus, registers=[184]`, `Stage 65 groups attached to existing poller: [186, 108, 96, 70]` — тот же poller, те же группы. Traceback/ImportError/timeout отсутствуют.

## 6. Read-only проверки после развёртывания

| Проверка | Результат |
|---|---|
| `/api/health` | 200; `status ok`, `read_only true`, `connection_status true`, **`auth_enabled: false`**, `api_key_env SUNLINK_API_KEY`, `ws_ticket_ttl_seconds 30`, **`cors_origins_count: 0`** |
| `/api/version` | 200; `api 2.1.0`, `gateway 2.0.0`, `read-only FC03` |
| `/api/telemetry/full` без ключа | 200; `sequence 2`, `stale false`, 10 категорий |
| `/api/telemetry/quality` без ключа | 200; `cycles 2`, `failed_cycles 0`, `error_count 0`, `jobs 4`, `errors []` |
| `/api/inverters` без ключа | 200 (auth выключен — прежняя совместимость) |
| `POST /api/auth/ws-ticket` без ключа | 200; `{"ticket":"","expires_in":0,"auth_enabled":false}` |
| WS `/ws` без ticket | `HTTP/1.1 101 Switching Protocols`; после `subscribe` приходит snapshot (`sequence 3`) |
| Свежесть T+~100 с | full `sequence 5`, quality `sequence 5`; T+~3 мин `sequence 6`, `cycles 6`, `connection_status true`, `stale false` |
| Журнал за время работы | 8 REST-запросов (наши проверки), **0 ответов 401/403**, ошибок нет |

Единственный Modbus owner сохранён: `ps` показывает ровно один `deye_gateway.py` (PID `17877`), других sunlink/deye/modbus-сервисов нет. Modbus TCP не держится постоянно — poller открывает соединение на цикл (так было и до deploy). FC06/FC16 не выполнялись.

**Поведение CORS при пустом `SUNLINK_CORS_ORIGINS`:** `allow_origins=[]` — браузерные cross-origin запросы к API теперь не получают `Access-Control-Allow-Origin`. Android (OkHttp) не браузер и CORS не затрагивает — REST/WS работают как раньше (подтверждено выше). Web UI, размещённый на другом origin, до добавления его origin в `SUNLINK_CORS_ORIGINS` работать с API не сможет. Домен Web UI не придумывался, wildcard с credentials не включался.

## 7. Env и секреты

Env не менялся: `cmp` с backup идентичен. `SUNLINK_API_KEY` не задан, production API key не генерировался. Секреты в Git, команды, логи и отчёт не добавлялись.

## 8. Rollback

**Не потребовался.** Сервис стабилен, REST/WS работают, auth выключен, ошибок нет. Backup оставлены на месте для будущих работ. Процедура при необходимости: `rsync -a --delete /opt/sunlink/backend-stage25b1.stage85-bak-20261204045447/ /opt/sunlink/backend-stage25b1/`, `cp -a /etc/sunlink/sunlink-https.env.stage85-bak-20261204045447 /etc/sunlink/sunlink-https.env`, `systemctl restart sunlink-https.service`.

## 9. Границы

Не менялись: `.env`, systemd unit, TLS/DNS/firewall/маршрутизация, SQLite (`storage/`), feature flags, расписание polling, регистры, инвертор, Ebyte, MikroTik. Web UI не разворачивался, APK не собирался и не публиковался, GitHub Release не создавался. Тесты, `.pyc`, локальные артефакты в production backend не копировались.

## 10. Изменённые файлы

- Prod: `/opt/sunlink/backend-stage25b1/api_auth.py` (new, `7ac3374`), `/opt/sunlink/backend-stage25b1/deye_gateway.py` (Stage 73 + auth/CORS Stage 84).
- Git: только этот отчёт `docs/stages/stage85-production-deployment.md`.

**Статус: PASS.** Stage 84 auth-слой развёрнут на production с выключенной авторизацией; старый Android продолжает работать без ключа; единственный Modbus owner сохранён; запрещённых изменений не было.
