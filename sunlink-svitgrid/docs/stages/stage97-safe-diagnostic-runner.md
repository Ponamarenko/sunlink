# Stage 97 — Safe one-command AM3 diagnostic runner

База: `4953355` (Stage 95), план `docs/research/stage96-session-plan.md`. Production **не трогал** — сервис не останавливал, диагностику на реальном инверторе не запускал, LCD не снимал, данных не имитировал.

## 1. Что реализовано

`scripts/run_am3_session.py` — один runner, который владелец запускает **одной командой**. Он не дублирует Modbus: использует `DataSourceConfig.from_env()` → `build_production_poller(cfg)` → `poller.attach_am3_diagnostics()` → `DiagnosticSession` (Stage 95) с тем же `_client` и `_cycle_lock`.

Порядок:
1. Preflight до каких-либо изменений: root (`euid==0`), сервис существует и `active`, нужные файлы (`data_source_config.py`, `services/production_pipeline.py`, `modbus/am3_diagnostics.py`), выходной каталог доступен для записи, нет другой живой сессии (неблокирующий `flock`).
2. Сохраняет исходное состояние сервиса (`LoadState/ActiveState/MainPID`) в `run-result.json`.
3. Только после успешного preflight — `systemctl stop sunlink-https.service`. Флаг намерения останова выставляется **до** вызова stop: если `systemctl` уйдёт в timeout, `finally` всё равно попробует поднять сервис.
4. Выполняет фиксированные шаги Stage 96: Unit ID **1**, `check_unit(1)`, группы 210–211 / 230–233 / 256 / 268 / 248–279 (4×8), только FC03, максимум 8 регистров на запрос, бюджет 24; при любом `error_class` — немедленная остановка с записью фактического класса ошибки.
5. `finally` (успех, ошибка, SIGTERM/SIGINT/KeyboardInterrupt) — `systemctl start`, проверка `active`, отдельная фиксация `service_restored` и `service_restore_active`.
6. Exit code: `0` — диагностика успешна и сервис восстановлен; `1` — ошибка/остановка диагностики (сервис восстановлен); `2` — сервис не восстановлен; `3` — preflight; `130` — прерывание. Diagnostic exit code и restore status пишутся **отдельно**.

## 2. Пакет результатов

Каталог по умолчанию `/opt/sunlink/backend-stage25b1/am3-session/`:
- `am3-session-96.json` — реальные raw-чтения (или частичные + ошибка);
- `lcd-96.csv` — шаблон ручной фиксации (timestamp, mode, LCD label/value, Unit ID, raw value, address, conditions);
- `am3-report-96.json` — отчёт сопоставления из реальных данных (`RAW_ONLY — no register semantics confirmed`);
- `am3-raw-96.csv`, `run-result.json`, `README.txt`.

Если диагностика не прошла, отчёт содержит **фактическую ошибку и частичные чтения**, никогда не выдуманные значения (отдельный тест).

## 3. Изменённые файлы

- `server/scripts/run_am3_session.py` (new) — runner, `Systemctl`, `SessionLock`, `write_bundle`, `run_steps`, `run_session`.
- `server/tests/test_run_am3_session.py` (new, 9 тестов) — fake systemd + fake Modbus.
- `docs/research/stage96-session-plan.md` — убраны ручные `systemctl stop/start` и heredoc; осталась **одна команда**.
- `docs/stages/stage97-safe-diagnostic-runner.md` — отчёт.

## 4. Тесты

| Набор | Результат |
|---|---|
| `tests/test_run_am3_session.py` | **9/9 OK** |
| Backend `unittest discover` | **542/542 OK** (было 533; +9) |

Сценарии: успешное чтение (9 запросов, все Unit ID 1, сервис `stop→start`, active); ошибка первого запроса (stop-step `unit-id-check`, 1 частичный raw, класс `timeout`); timeout в группе 210–211 — немедленная остановка; отказ восстановить сервис (exit 2, diagnostic exit 0 зафиксирован отдельно); прерывание сигналом (сервис поднят, частичные результаты сохранены); отказ `systemctl stop` (всё равно пытается восстановления); preflight root/service/lock; Unit ID 2/3 и FC04/write-функции недоступны; шаблон LCD содержит нужные колонки. Web (68/68) и Android (347/347) не менялись.

## 5. Одна команда для владельца

```bash
sudo /opt/sunlink/venv/bin/python /opt/sunlink/backend-stage25b1/scripts/run_am3_session.py
```

Затем владелец заполняет `am3-session/lcd-96.csv` по LCD (до/после чтения, не меняя настроек) и передаёт `am3-session-96.json` + `lcd-96.csv` разработчику. Никаких отдельных `systemctl stop`/`start` и ручных heredoc больше нет.

## 6. Границы и rollback

Не выполнялись: физическая сессия, остановка production-сервиса, подключение к production для диагностики, FC06/FC16, записи, изменения настроек инвертора, расписания polling, Ebyte/MikroTik, backend production, Android/Web. Уровни доказательности регистров не менялись. Rollback: `git revert` commit'а Stage 97.

**Статус: READY (repo-only).** Runner готов; реальная сессия и анализ results — после того как владелец выполнит одну команду и передаст файлы.
