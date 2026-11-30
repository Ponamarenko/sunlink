# Stage 72 — Block Polling Optimization

База: `3f2b714ad51766364435141859c568df68d99d53` (Stage 71 analysis).
Только локальная разработка и mock-тесты. Production backend, `.env`, feature flags, расписание, инвертор, Ebyte и сеть не изменялись. FC06/FC16 и реальные Modbus-запросы не выполнялись. APK и Release не публиковались.

## 1. Старая и новая структура FC03-заданий

**Было (Stage 65/66):** 18 одиночных `ReadJob` (по одному параметру), `jobs_per_cycle=4`, интервал 30 с:
- PV — 11 заданий → 3 цикла → 90 с;
- Energy — 6 заданий → 2 цикла → 60 с;
- все 18 → 5 циклов → 150 с.

**Стало (Stage 72):** 4 блочных FC03-задания в том же `DeyePollingService`:

| block_id | Адрес | Count | Поля | Confidence |
|---|---:|---:|---|---|
| `pv_power` | 186 | 3 | PV1/2/3 power | CONFIRMED_MODEL (3) |
| `pv_analog` | 108 | 7 | daily PV + PV1/2/3 voltage/current | CONFIRMED_FAMILY |
| `pv_total` | 96 | 2 | total PV energy (DWORD 96+97) | CONFIRMED_FAMILY |
| `energy` | 70 | 8 | battery daily/total charge/discharge, grid daily import/export (70–77) | CONFIRMED_FAMILY |

`jobs_per_cycle=4`, `max_block=8`, цикл 30 с. Все 4 блока выполняются **за один цикл**. Register 150 намеренно исключён: его масштаб не подтверждён и UI показывает «Перевіряється». Активный SOC (184) по-прежнему читается в начале каждого цикла тем же poller.

Confidence не повышался: блочное чтение — только транспортная оптимизация, не новое доказательство регистра.

## 2. Декодирование блока

`ExtendedJobQueue.decode()` для `job.is_block` вызывает новый `_decode_block()`:
- по `parameter_names` находит `ExtendedRegister` в Stage 64 каталоге;
- берёт нужные слова из одного FC03-ответа (учитывая DWORD low+high);
- декодирует каждый параметр через существующий `decode_extended()`;
- возвращает несколько `TelemetryValue` с исходными `confidence`, `unit`, `raw_value`, `register_address`.

Неподтверждённые/registration conflict адреса в блоки не попадают. High-word регистры 73/75/97 декодируются только как часть DWORD, не как отдельные параметры.

## 3. Обработка таймаутов и ошибок

- Блочные задания создаются с `max_retries=0`: один FC03 на блок за цикл, без немедленных повторов.
- `ExtendedJobQueue` получил cooldown `SUNLINK_EXTENDED_ERROR_COOLDOWN` (по умолчанию 90 с = 3 цикла). Упавший блок пропускается в `next_jobs()`, остальные блоки продолжают читаться в том же цикле.
- Ошибка одного блока не обнуляет значения других: `_extended_values` переносит ранее декодированные значения с `carried_over=true` и **сохранённым `last_updated`** (исправлено в `DeyePollingService._run_cycle`).
- `record_success()`/`record_failure()` потокобезопасно обновляют счётчики, время последнего/максимального FC03 и число timeout; таймаут не маскируется как успех.
- При частичном decode ошибки фиксируются, но успешно декодированные соседние поля сохраняются.
- Изолированное восстановление: после истечения cooldown блок снова попадает в очередь; отдельный Modbus-клиент для этого не создаётся.

## 4. Измерения и диагностика

- `JobStats`: `attempts`, `successes`, `failures`, `timeouts`, `last_duration_ms`, `max_duration_ms`, `last_success_monotonic`, `last_failure_monotonic`.
- `extended_polling.blocks` в статусе poller содержит потокобезопасный `stats_snapshot()` по каждому адресу.
- `PollingStats.last_cycle_ms` и `cycles` теперь измеряются внутри `read()` (один счётчик вместо дублирования в `_poll_loop`).
- REST `/status` и `/api/telemetry/quality` экспонируют `last_cycle_ms`, `cycles`, `failed_cycles`, `error_count`; WS `status` получает те же поля через published status.

## 5. Ожидаемый интервал и нагрузка

| Сценарий | FC03/30 с | Регистров/30 с | Полный круг |
|---|---:|---:|---:|
| До Stage 72 | 4 extended + 1 SOC | ~5–7 | 150 с |
| После Stage 72 | 4 блока + 1 SOC | 20 | **30 с** |

Число FC03-кадров на цикл не выросло; выросло число регистров внутри каждого кадра (≤8 на блок, что укладывается в текущий `max_block=8` и ниже upstream `MAX_BLOCK=16`).

## 6. Тесты

Backend: `python3 -m unittest discover -s tests -p 'test_*.py'` — **472/472 PASS** (было 460/460; +12 новых Stage 72).

12 сценариев: форма 4 блоков, ≤4 extended FC03 за цикл, SOC и один владелец, успешный блок обновляет только свои поля, ошибка блока изолирована, timeout сохраняет previous values, cooldown без немедленного retry, `last_updated` соседа не обновляется ошибочно, диагностика длительностей/ошибок, REST/WS один snapshot, несколько WS-клиентов не добавляют Modbus, неполный кадр не стирает значения (покрыто также Android `Stage70FlickerFixTest`).

Старые тесты Stage 65/66 обновлены под новый контракт (18 одиночных заданий → 4 блока; GRID flag намеренно не создаёт задания для 150). Это отражение изменённого поведения, а не ослабление проверок.

Android: `./gradlew testDebugUnitTest --offline` — **318/318 PASS** (без изменений относительно Stage 70). Android-исходники в Stage 72 не менялись, Paparazzi-эталоны не перезаписывались.

## 7. Изменённые файлы

1. `server/services/stage65_activation.py` — `BlockSpec`, `BLOCK_SPECS`, блочный `build_jobs()`.
2. `server/services/extended_queue.py` — block decode, cooldown, запись/снимок метрик.
3. `server/services/deye_polling_service.py` — измерение цикла, transfer `last_updated`, record outcomes.
4. `server/deye_gateway.py` — REST/WS диагностические поля.
5. `server/tests/test_stage65_telemetry_activation.py` — обновлён под block contract.
6. `server/tests/test_stage66_validation.py` — обновлён под 4 блока.
7. `server/tests/test_stage72_block_polling.py` — новый, 12 тестов.
8. `docs/stages/stage72-block-polling-optimization.md` — этот отчёт.

## 8. Ограничения и риски

- Оптимизация **не включена на production**: флаги, `.env`, systemd и код сервера не трогались. Для получения эффекта потребуется отдельный контролируемый deployment.
- Cooldown 90 с означает, что после ошибки блок вернётся не ранее чем через 3 цикла; это сознательная плата за отсутствие шторма повторов при текущих TimeoutError.
- Блок 70–77 содержит high-word регистры 73/75, которые не являются отдельными подтверждёнными параметрами; они декодируются только как часть DWORD.
- Register 150 остаётся неподтверждённым и скрытым в UI; в оптимизированную телеметрию не входит.
- Реальный прирост до 30 с должен быть подтверждён после deployment через `last_cycle_ms` и `blocks.*.last_duration_ms`; в mock-тестах проверена только логика.

## 9. Подтверждение безопасности

Единственный владелец Modbus — `DeyePollingService`; второго client/poller/process/потока нет. FC06/FC16 и любые записи не выполнялись. Production, `.env`, feature flags, SQLite, инвертор, Ebyte, MikroTik и TLS не изменялись. `мобильное приложение.txt` сохранён.

Commit Stage 72 создаётся после отчёта; hash сообщается в финальном ответе.
