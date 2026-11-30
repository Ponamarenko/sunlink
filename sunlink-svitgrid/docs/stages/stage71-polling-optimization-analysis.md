# Stage 71 — Telemetry Polling Optimization Analysis

Дата: 2026-11-30. База: `40343f4120eef8464910e8f403cddba99858bd2d`.
**Только анализ.** Код, production backend, `.env`, feature flags, расписание, инвертор и сеть не изменялись. Ни одного FC06/FC16 и дополнительного физического опроса не выполнялось. Production API читался только read-only длядля наблюдения last_error/режима.

## 1. Текущая фактическая схема опроса

Путь задания от планировщика до FC03:

1. `__main__` (`deye_gateway.py`) при `SUNLINK_DATA_SOURCE=deye_modbus` создаёт `build_production_poller()` → один `DeyePollingService` с одним `ReadOnlyModbusClient`/`ModbusTcpTransport`.
2. `attach_to_gateway()` подключает publisher к `TelemetryHub`; `poller.start()` запускает **один** поток `_poll_loop`.
3. `SUNLINK_TELEMETRY_PV/GRID/ENERGY=true` → `services/stage65_activation.attach_to_poller()` создаёт `ExtendedJobQueue` с **18 одиночными ReadJob** (по одному на параметр, count=1 или 2) и `jobs_per_cycle=4`.
4. Каждые 30 с `_poll_loop()` → `read()` → `_cycle_lock` → `_run_cycle()`:
   - FC03 регистра 184 (SOC, активный опрос);
   - `_run_extended_jobs()` → `queue.next_jobs()` возвращает 4 задания round-robin → `ReadOnlyModbusClient.read_holding_registers(address, count, unit_id)` → один FC03 на задание;
   - при ошибке — до `max_retries+1` попыток (по умолчанию 2);
   - декодирование через `ExtendedJobQueue.decode()` → `decode_extended()` → **одно** TelemetryValue на задание.
5. `TelemetrySnapshot` публикуется атомарно; `last_updated` проставляется только реально декодированным значениям, остальные переносятся с `carried_over=true`; hub вычисляет `updated_fields`/`stale_fields`.

### Точная причина задержки

| Группа | Заданий | jobs_per_cycle | Циклов | Период при 30 с |
|---|---:|---:|---:|---:|
| PV (109–114, 186–188, 108, 96) | 11 | 4 | ceil(11/4)=3 | **90 с** |
| Energy (70,71,72,74,76,77) | 6 | 4 | ceil(6/4)=2 | **60 с** |
| Grid voltage (150) | 1 | 4 | 1 | 30 с |
| Все 18 | 18 | 4 | ceil(18/4)=5 | **150 с** |

Задержка — не в транспорте и не в hub, а в том, что **один параметр = один FC03-запрос**, а за цикл выполняется только 4 таких запроса. Увеличение `jobs_per_cycle` или интервала не рассматривалось как безопасное без оценки нагрузки.

### Наблюдаемое состояние production (read-only)

`/status` и `/api/telemetry/quality` показали `connection_status=true`, `polling_state=online`, `extended_polling.jobs=18`, но `last_error` содержал `TimeoutError` для 184 и 70/71/72/74, `error_count=9`. При этом `last_cycle_ms`, `cycles` и `failed_cycles` в REST-ответе **отсутствуют** (поле есть в `poller.get_status()`, но gateway его не пробрасывает) — измерить фактическое время FC03 через API сейчас нельзя. Это важный пробел для следующего этапа.

## 2. Сравнение с upstream maxbanton/hass-deye-local v0.7.0

Изучен tag `v0.7.0`, commit `8658e8604b3f756348cd895e2a6cd429c6d060e0`, лицензия MIT. Использован только как технический источник; HA, BLE, entity, UI и write-код не переносились.

| Аспект | Upstream v0.7.0 | SunLink сейчас |
|---|---|---|
| Группировка | `protocol.plan_blocks(addresses, max_block=16, max_gap=4)` сливает соседние адреса | 18 отдельных ReadJob, каждый — отдельный FC03 |
| Чтение | `coordinator._async_read(blocks)` → один FC03 на блок, `snapshot.update(zip(range(start,start+count), values))` | `_run_extended_jobs()` → один FC03 на параметр, `decode_extended()` возвращает одно значение |
| Интервал | `DEFAULT_SCAN_INTERVAL=30`, все блоки читаются за цикл | 30 с, но только 4 из 18 заданий |
| Лимит блока | `MAX_BLOCK=16` | `max_block=8` (текущая проверка в `validate_job`) |
| Stale | `STALE_TIMEOUT=60`, `max(60, 2*interval)` | 90 с (`SUNLINK_TELEMETRY_STALE_SECONDS`) |
| Медленные группы | `SETTINGS_INTERVAL=60`, `BATTERY_SCAN_INTERVAL=300` | всех extended-полей одинаковый 30/60/90/150 с в зависимости от позиции в очереди |

Карта `single_phase_hybrid` upstream (`models.py:733+`) подтверждает те же адреса 109–114, 186–188, 96/97, 108, 70–77, 150, что и наш Stage 64 каталог. Но это ** семейная** карта (коды `0x0003/0x0300`), а не документальное подтверждение конкретно для AM3; confidence из Stage 62/64 сохраняется без изменений.

## 3. Предлагаемые блоки FC03

Применение той же идеи `plan_blocks` к нашим 18 адресам (с учётом неявных high-word регистров 73/75/97) даёт:

| Блок | Start | Count | Регистры | Поля | Confidence | Сейчас | Предлагаемо |
|---|---:|---:|---|---|---|---:|---:|
| PV power | 186 | 3 | 186–188 | PV1/2/3 power | CONFIRMED_MODEL (3) | 90 с | **30 с** |
| PV analog + daily | 108 | 7 | 108–114 | daily_pv_energy, PV1/2/3 V/I | CONFIRMED_FAMILY (7) | 90 с | **30 с** |
| PV total | 96 | 2 | 96–97 | total_pv_energy_low | CONFIRMED_FAMILY | 90 с | **30 с** |
| Energy | 70 | 8 | 70–77 | batt charge/discharge daily+total, grid import/export | CONFIRMED_FAMILY | 60 с | **30 с** |
| Grid voltage | 150 | 1 | 150 | grid_voltage_l1 (в UI «Перевіряється») | CONFIRMED_FAMILY, но конфликт масштаба | 30 с | **исключить/не учитывать как пользу** |

**Ключевой вывод:** четыре подтверждённых блока (186/108/96/70) укладываются в текущий `jobs_per_cycle=4`. При приоритетном порядке PV→Energy все четыре читаются **в одном 30-секундном цикле**. FC03-кадров за цикл остаётся столько же, сколько сейчас (4 extended + 1 активный 184), но каждый кадр читает 2–8 регистров вместо одного. Registers read per cycle вырастает с ~4–6 до 20, что всё ещё ниже upstream (≈71 регистр за цикл при MAX_BLOCK=16).

## 4. Расчёт нагрузки

| Сценарий | FC03/30 с | Регистров/30 с | Полный круг | Риск |
|---|---:|---:|---:|---|
| Сейчас (18 одиночных job) | 4 extended + 1 active = 5 | ~5–7 | 150 с | уже есть TimeoutError в production |
| 4 блока, jpc=4 (рекомендуется) | 4 extended + 1 active = 5 | 20 | **30 с** | низкий: число кадров не растёт, блок ≤8 регистров |
| 5 блоков incl. 150, jpc=5 | 5 extended + 1 active = 6 | 21 | 30 с | выше на 1 кадр; 150 в UI скрыт — пользы нет |
| Увеличение jpc до 18 | 18 + 1 | ~21 | 30 с | **не рекомендуется**: 19 кадров/30 с и риск при таймаутах |

При текущих таймаутах важно **не увеличивать** число повторных попыток: сейчас `max_retries=1` даёт до 2 FC03 на проблемный адрес. Предлагается для телеметрических блоков один attempt, а при ошибке — сохранить последнее значение с per-field stale (уже реализовано в Stage 63/70).

## 5. Что можно ускорить без риска

- PV1/2/3 voltage/current/power, total PV power, daily/total PV energy — все подтверждены Stage 62/64 и уже включены в production; группировка не меняет адреса, масштабы и знаки.
- Battery daily/total charge/discharge и grid daily import/export — те же 8 смежных регистров 70–77.
- Сроки: 30 с для PV и Energy при сохранении 30-секундного базового цикла.

Нельзя активировать: 90/91 (offset/resolution conflict), 169 (×10/×1), 175/178 (семантика), 182/189/194, 81/82, 103/104, TOU 248–279, BMS 0x0138, battery modules 0x2730+N×0x26, 52 R/W. Register 150 можно оставить в очереди, но нельзя выдавать 75.8 В за достоверное напряжение.

## 6. План следующего этапа (предложение, не внедрять без разрешения)

1. Ввести `BlockReadJob` (address, count, список ожидаемых параметров) вместо 18 одиночных ReadJob — внутри **того же** `DeyePollingService` и `ExtendedJobQueue`.
2. Расширить `ExtendedJobQueue.decode()` для блока: `decode_extended` по каждому адресу/слову, DWORD-сборка low+high, несколько `TelemetryValue` на один FC03-ответ; сохранить `timestamp`, `origin`, `carried_over`.
3. Упорядочить задания по приоритету: PV power → PV analog/daily → PV total → Energy; 150 — опционально и всегда с пометкой «Перевіряється».
4. Оставить `jobs_per_cycle=4`, `max_block=8`, интервал 30 с; не трогать production флаги без отдельного согласования.
5. Экспонировать в REST/WS `last_cycle_ms`, `cycles`, `failed_cycles`, `error_count`; измерить реальное время FC03 до/после и только затем рассматривать 30 с как гарантию.
6. На error path: один attempt на блок, last-good + per-field stale, без подмены значений нулями.
7. Тесты на mock-транспорте: 4 блока → все 18 значений за один цикл; частичная ошибка блока не стирает чужие поля; DWORD 96/72/74; timestamp/carried_over; отсутствие второго poller и FC06/FC16.

## 7. Ожидаемый эффект

PV и Energy обновляются **каждые 30 с вместо 90/60 с**, полный набор — **30 с вместо 150 с** при том же числе FC03-кадров на цикл. Эффект достижим без new Modbus client, без изменения registers, масштабов, production backend и без включения конфликтных адресов. Реализация не выполнялась: нужен отдельный этап и разрешение на deployment.

## 8. Подтверждение ограничений

- Код Stage 61–70 не менялся; production backend, `.env`, feature flags, systemd, SQLite — без изменений.
- Ни одного Modbus-записи или физического эксперимента; upstream использован только как справочник, его код/HA/BLE/UI не переносились.
- Production читался только через GET/PUT-безопасные endpoint-ы `/status` и `/api/telemetry/quality`; секреты не выводились.

Источник: https://github.com/maxbanton/hass-deye-local @ `v0.7.0` / `8658e860` (MIT), `custom_components/deye_local/{protocol.py,coordinator.py,models.py,const.py}`.
