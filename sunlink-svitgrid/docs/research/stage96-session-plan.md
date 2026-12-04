# Stage 96 — первая физическая AM3 read-only сессия (ПЛАН, не выполнена)

Статус: **Physical session NOT performed.** У OpenCode нет доступа к LCD инвертора и нет разрешения останавливать `sunlink-https.service`. Данные не имитировались; коммит/пуш по заданию не делается до реальных результатов.

## Проверки перед запуском (выполнены)

- `main` = `4953355` (`Add read-only AM3 physical verification tooling`), процедура `docs/research/am3-diagnostic-procedure.md` на месте.
- `DiagnosticSession`: `enabled=False` по умолчанию, `enable(owner_action)` — единственный путь включения; `UNIT_ID_ALLOWLIST=(1,2,3)` без авто-перебора; `ALLOWED_FUNCTIONS=(3,4)`, FC03 реализован, FC04 явно отвергается; `MAX_REGISTERS_PER_READ=8`, `MAX_REQUESTS_PER_SESSION=24`;каждая группа читается только через FC03.
- В исходнике диагностики **0** write-токенов (`write_register`, `sendall`, `ModbusTcpTransport(`, `socket.create_connection`, `0x06`, `0x10`).
- `attach_am3_diagnostics()` использует `self._client` и `self._cycle_lock` существующего poller'а; новый транспорт не создаётся; каждое чтение держит тот же lock (`_lock.acquire()` → `read_with_details(...)` → release).
- Тесты Stage 95: 13/13, backend 533/533.

## План одной сессии (Unit ID 1)

| Шаг | Действие | Запросов | Регистры |
|---|---|---:|---|
| 1 | `check_unit(1)` | 1 | 184 (1 reg) |
| 2 | `read_group(1, "battery_current_limits")` | 1 | 210–211 (2) |
| 3 | `read_group(1, "legacy_config")` | 1 | 230–233 (4) |
| 4 | `read_group(1, "tou_power_256")` | 1 | 256 (1) |
| 5 | `read_group(1, "tou_soc_268")` | 1 | 268 (1) |
| 6 | `read_group(1, "tou_all")` | 4 | 248–255, 256–263, 264–271, 272–279 (по 8) |

Итого **9 запросов** (лимит 24), максимум 8 регистров на запрос, только FC03. Unit ID 2 и 3 **не проверяются** — только отдельные явно подтверждённые сессии.

**Критерий остановки:** если любой `RawRead.error_class` непустой (`timeout`, `disconnect`, `stale_reply`, `protocol_error`, `other_error`) — немедленно `session.disable()`, сохранить JSON, прервать сессию, не делать остальные группы, доложить. Не «продолжать ради результата».

## LCD-сверка (владелец делает вручную)

До и после чтения (в пределах одного цикла, без изменения настроек): время, режим работы, SOC, напряжение/ток/мощность батареи, PV1/PV2/PV3, Grid, Load, TOU — только просмотр. Записать в `lcd.csv` колонки `timestamp,mode,lcd_label,lcd_value,unit_id,raw_value,address,conditions`.

Семантика не назначается по одному совпадению: нужны повторяемость показаний и независимое совпадение с LCD. `CONFIRMED_MODEL` не повышается без официальной карты/достаточных доказательств.

## Одна готовая команда запуска (Stage 97)

Больше НЕ нужно вручную выполнять `systemctl stop` / `systemctl start`, heredoc и копирование файлов. Владелец выполняет **только одну команду** на хосте `sunlink`:

```bash
sudo /opt/sunlink/venv/bin/python /opt/sunlink/backend-stage25b1/scripts/run_am3_session.py
```

Runner сам: проверит root, существование/активность `sunlink-https.service`, нужные файлы и отсутствие другой сессии; сохранит исходное состояние; остановит сервис; выполнит фиксированные шаги Stage 96 через существующий `build_production_poller` → `attach_am3_diagnostics()` → `DiagnosticSession` (Unit ID 1, FC03, 8 регистров/запрос, лимит 24, остановка при первом `error_class`); через `finally` вернёт сервис и проверит, что он снова active; отдельно запишет exit code диагностики и результат восстановления.

Пакет результатов: `/opt/sunlink/backend-stage25b1/am3-session/` — `am3-session-96.json`, `lcd-96.csv` (шаблон), `am3-report-96.json`, `am3-raw-96.csv`, `run-result.json`, `README.txt`.

Владелец заполняет `lcd-96.csv` (до/после чтения, не меняя настроек) и передаёт разработчику `am3-session-96.json` + `lcd-96.csv` (можно вместе с `am3-report-96.json`). Дальнейший офлайн-экспорт: `python3 scripts/am3_diagnostic_report.py ...`.

## Ограничение

Без остановки сервиса безопасная сессия невозможна: иначе Modbus одновременно использовали бы poller и диагностика (второй активный пользователь). Код расписания polling не меняется; это локальная операция владельца. Никаких FC06/FC16, записей и изменений настроек инвертора. Production deployment не выполнять.
