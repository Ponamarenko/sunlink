# Stage 73 — Controlled Production Deployment of Stage 72

Дата: 2026-11-30. Целевой commit: `7eee919a6d246063b2fb98db233473cec6f5c33c` (`Optimize Deye telemetry polling with FC03 blocks`).
Разрешение пользователя на deployment и перезапуск `sunlink-https.service` получено. Rollback не потребовался и не выполнялся.

## 1. Исходное состояние (до изменений)

- SSH-доступ `root@192.168.25.20` — успешен, hostname `sunlink`.
- `sunlink-https.service`: `active/running`, `NRestarts=0`, `ExecMainStartTimestamp=Mon 2026-11-30 08:20:29 EET`.
- WorkingDirectory: `/opt/sunlink/backend-stage25b1`; EnvironmentFile: `/etc/sunlink/sunlink-https.env`; ExecStart: `/opt/sunlink/venv/bin/python deye_gateway.py`.
- Один backend-процесс: PID `13915`.
- Production-код не содержал `BLOCK_SPECS` / `error_cooldown_seconds` — Stage 72 отсутствовал (деploy был на уровне Stage 66/67).
- Feature flags до deployment (только имена и значения, без секретов):

| Флаг | До | После |
|---|---|---|
| `SUNLINK_TELEMETRY_PV` | `true` | `true` |
| `SUNLINK_TELEMETRY_GRID` | `true` | `true` |
| `SUNLINK_TELEMETRY_ENERGY` | `true` | `true` |
| `SUNLINK_TELEMETRY_LOAD` | `false` | `false` |
| `SUNLINK_STAGE64_EXTENDED` | `false` | `false` |
| `SUNLINK_EXTENDED_POLLING` | `false` | `false` |
| `SUNLINK_PHYSICAL_POLL_INTERVAL` | `30` | `30` |

Свободное место на `/opt/sunlink`: ~90 ГБ. Неожиданных состояний не обнаружено.

## 2. Резервное копирование

Создано `2026-11-30 13:29:01` (новое, предыдущие копии Stage 67 не перезаписаны):
- `/opt/sunlink/backend-stage25b1.stage73-bak-20261130132901` — полная копия backend с сохранением прав и владельцев;
- `/etc/sunlink/sunlink-https.env.stage73-bak-20261130132901` — копия env с режимом `0600` (содержимое не выводилось).

SQLite, логи и пользовательские данные не удалялись и не перезаписывались.

## 3. Deployment

Залит **исключительно commit `7eee919`** через `git archive` из локального репозитория: 38 Python-файлов сервера в `/opt/sunlink/backend-stage25b1`. `.env`, systemd unit, SQLite, TLS, gateway, DNS/firewall, Ebyte и инвертор не менялись. Проверки после заливки:

- `BLOCK_SPECS` в `services/stage65_activation.py` — найден;
- `error_cooldown_seconds` в `services/extended_queue.py` — найден;
- `compileall` — успешен.

## 4. Перезапуск

Только `sunlink-https.service`, в `13:29:24 EET`. После перезапуска:

- `ActiveState=active`, `SubState=running`, `NRestarts=0` (включая повторную проверку через ~10 минут);
- один процесс `deye_gateway.py`, PID `14250`;
- в логах: `Production pipeline attached: deye_modbus, registers=[184]` и `Stage 65 groups attached to existing poller: [186, 108, 96, 70]`;
- ошибок импорта, traceback и timeout в логах нет.

## 5. Read-only проверка REST/WS

T0 (сразу после перезапуска, 2 цикла): `sequence=2`, REST full и WS frame совпадали по sequence и значениям: SOC 93.0 %, PV1 431 Вт, PV2 232 Вт, PV3 196 Вт, total 859 Вт, grid import 20.4 kWh. WS handshake: `HTTP/1.1 101 Switching Protocols`.

T1 (после 95 с ожидания, 6 циклов): `sequence=6`, SOC timestamp обновился с `11:29:55` на `11:31:58 UTC`; PV1 изменился 431 → 425 Вт, PV2 232 → 237 Вт — это реальные обновления, а не кэш. Разница cycles 2→6 за ~123 с ≈ **30 с на цикл**.

Финальная проверка: WS `sequence=7` == quality `sequence=7`. Per-field метаданные: `battery_soc` origin `active_poll`, PV/energy поля origin `extended_poll`, `carried_over=false`, `last_updated` равны timestamp текущего цикла, `stale_fields=[]`.

## 6. Диагностика и четыре блока

После 6 циклов (`/api/telemetry/quality`):

| Блок | Адреса | Attempts | Successes | Failures | Timeouts | last_duration_ms | max_duration_ms | cooldown |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `pv_power` | 186–188 | 6 | 6 | 0 | 0 | 39.9 | 44.3 | false |
| `pv_analog` | 108–114 | 6 | 6 | 0 | 0 | 48.6 | 49.2 | false |
| `pv_total` | 96–97 | 6 | 6 | 0 | 0 | 37.8 | 45.1 | false |
| `energy` | 70–77 | 6 | 6 | 0 | 0 | 51.1 | 55.2 | false |

`extended_polling.jobs=4`, `jobs_per_cycle=4`, `executed=[186,108,96,70]`, `errors=[]`.
`last_cycle_ms` — 2360.586 ms на втором цикле (включая длительный стартовый/read) и 238.872 ms в устойчивом режиме. `cycles=6`, `failed_cycles=0`, `error_count=0`, `last_error=null`, `missed_cycles=0`.

All 18 подтверждённых полей (`known_parameters=23`, `available_parameters=23` — включая legacy-поля full-модели) обновляются за один 30-секундный цикл. Cooldown не активировался: ошибок не было. Поведение при ошибке блока и отсутствие слишком частых повторов проверены в mock-тестах Stage 72, на production таймаутов не наблюдалось.

## 7. SOC и безопасность

- SOC (регистр 184) продолжает обновляться каждые ~30 с в активном цикле: 93.0 %, timestamp `11:29:55` → `11:31:58` → `11:32:28 UTC`, origin `active_poll`, `carried_over=false`.
- Grid voltage остаётся неподтверждённым: в конфигурации блоков регистра 150 нет, в WS `grid_voltage_l1=null`; отображение в Android не менялось.
- FC06/FC16 и другие записи не выполнялись. Второй Modbus-клиент/poller/процесс не создан (`ps` показывает один процесс). Адреса, масштабы и знаки не менялись.
- `.env` и feature flags не изменялись; Android-код, APK и Release не трогались.

## 8. Rollback и итог

Rollback **не выполнялся**: сервис стабилен, REST/WS работают, SOC сохраняется, все четыре блока имеют подтверждённые успешные чтения, ошибок и рестартов нет. Резервные копии оставлены на случай будущих работ.

**Статус: PASS.** Stage 72 развёрнут на production в границах разрешения, единственный Modbus owner сохранён, диагностические метрики доступны, запрещённых изменений не было.

## 9. Изменённые файлы

- Prod: заменены Python-исходники backend на commit `7eee919`; backup-пути указаны в §2.
- Git: только этот отчёт `docs/stages/stage73-production-deployment.md` (отдельный commit, Stage 72 commit не переписывался).
