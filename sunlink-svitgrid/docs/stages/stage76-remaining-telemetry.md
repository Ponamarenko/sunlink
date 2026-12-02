# Stage 76 — Remaining Telemetry: Evidence-Based Parameter Expansion

База: `ffbdd5e91d9af22e25e9adee371a020c095ca5de` (Stage 75).
Исследование и mock-проверки в репозитории. Production, `.env`, feature flags, systemd, SQLite, инвертор, Ebyte и сеть не изменялись. Реальных Modbus-запросов, FC06/FC16 и APK/Release не было.

## 1. Текущее состояние (факт по коду)

| Состояние | Параметры |
|---|---|
| Реализовано и включено в production Stage 73 | SOC 184; блоки 186–188, 108–114, 96–97, 70–77 (18 полей); `jobs_per_cycle=4`, цикл 30 с |
| Реализовано в репозитории, но выключено | Battery voltage 183 — merged FC03 183–184 под `SUNLINK_TELEMETRY_BATTERY=false`; master flag не активирует |
| Конфликт / UNKNOWN, не активировано | 169, 79, 164/165, 178, 84/85, 182, 189/190/191/192, 90/91, BMS, TOU, battery modules, 150 |

Все четыре Stage 72-блока, merged 183–184, `max_block=8`, cooldown и freshness semantics сохранены без изменений.

## 2. Таблица семи кандидатов

| # | Параметр | Адрес / count | Тип, scale, единица | Источник | Уровень для AM3 | Статус | Причина исключения |
|---:|---|---|---|---|---|---|---|
| 1 | Grid power | 169 / 1 | S16, ×10 (Stage 62/64, kbialek, MarkLabs) или ×1 (legacy/SG01LP1); W | upstream v0.7.0 `models.py:678,757,689-711`; Stage 62/64 catalog | `CONFLICT` | conflict | Upstream определяет coarse-множитель **во время выполнения** по балансу `grid+inverter=load`; offline-доказательства для AM3 нет. Адрес не в `production_allowed_registers()` |
| 2 | Grid frequency | 79 / 1 | U16, ×0.01 Hz | upstream `models.py:756` (`0x004F`); таблица A; Stage 62 catalog указывает 192 | `PARTIALLY_RESOLVED` | insufficient | Два источника согласны, но адрес не в allowlist; Stage 62/64 расхождение 79/192; подтверждения прошивки AM3 нет |
| 3 | Grid current L1/L2 | 164/165, 1 | S16, ×0.01 A | upstream family map (`0x00A4/0x00A5`) | `INDEPENDENT_SOURCE` | insufficient | Нет `CONFIRMED_FAMILY/MODEL`, нет transport compatibility через Ebyte, адреса не в allowlist |
| 4 | Load power | 178 / 1 | S16 ×1 W (upstream `0x00B2`); Stage 64: 175 = Inverter power | upstream `models.py:679,763`; Stage 64 catalog | `CONFLICT` | conflict | Явное расхождение семантики 175/178; пользователь прямо запретил активацию 175/178; адрес не в allowlist |
| 5 | Load energy daily/total | 84 / 1, 85–86 / 2 | ×0.1 kWh | upstream `models.py:793-794`; Stage 62 catalog rejected legacy | `CONFLICT` | conflict | Stage 62 отклонил адреса для AM3; upstream — family-level; адреса не в allowlist |
| 6 | Battery temperature | 182 / 1 | U16, ×0.1 °C, offset 1000 raw (upstream) | upstream `temperature()`; Stage 62/64 catalog | `CONFLICT` | conflict | Историческое не физически значение; `deye_readonly_adapter` исключает регистр; соседство с 183/184 не доказательство; адрес не в allowlist |
| 7 | Battery current / power | 191 / 1; 190 / 1 | 191 S16 ×0.01 A coarse; 190 S16 ×1 W, знак заряд/разряд | upstream `models.py:682-683,714-729`; Stage 62/64 catalog | `CONFLICT` | conflict / blocked | Upstream использует runtime-детектор coarse для тока; знак и масштаб 190 не подтверждены; 191 в allowlist, но явно заблокирован пользователем; 190 не в allowlist |

Дополнительно: `production_allowed_registers()` содержит только 175 и 192 из спорных адресов, но оба заблокированы конфликтами; остальные кандидаты вообще не разрешены для чтения.

## 3. Выбор

**Ни один из семи кандидатов не имеет достаточных доказательств для активации.** Confidence не повышался; ни один новый регистр не добавлен. Это исследовательский PASS по второму критерию Stage 76: карта оставшихся параметров и конкретные причины, почему их нельзя включать.

Ключевая причина для всех: либо неразрешённый конфликт масштаба/семантики, либо только family-level источник при отсутствии AM3-подтверждения, либо адрес не разрешён для чтения (`production_allowed_registers()`). Даже при гипотетическом подтверждении любой из этих адресов потребовал бы **пятого независимого FC03-задания**, что при `jobs_per_cycle=4` увеличило бы интервал существующих PV/Energy/SOC до 60 с — это прямо запрещено Stage 76.

## 4. Что нужно для следующего шага (без выполнения сейчас)

1. Для 169/190/191 — synchronized FC03 read-back + сверка с HMI инвертора придвух разных нагрузках, чтобы зафиксировать coarse/dense режим и знак; только после этого можно менять confidence.
2. Для 79/192/178/84/85 — документация именно для `SUN-12K-SG02LP1-EU-AM3` (не family map) или HMI-сверка семантики.
3. Для 182 — проверка физической правдоподобности на той же прошивке и снятие конфликта с историческими выбросами.
4. Для 164/165 — доказательство доступности через Ebyte RS485-LAN и model-level подтверждение.
5. Любое включение новых адресов — отдельный этап с пересчётом `jobs_per_cycle`/времени цикла и сохранением 30-секундного интервала для текущих полей.

## 5. Изменения и тесты

Изменён только этот отчёт; код polling, DTO, Android и конфигурация не менялись.

- Python: `python3 -m unittest discover -s tests -p 'test_*.py'` — **486/486 PASS** (без изменений логики).
- Android: `./gradlew testDebugUnitTest --offline` — **320/320 PASS** (без изменений). Paparazzi-эталоны не перезаписывались.

## 6. Подтверждение ограничений

Production API/сервер не трогались; `.env`, feature flags и systemd не изменялись; реальных Modbus-запросов и записей не было; второго poller/client не создавалось; инвертор, Ebyte, MikroTik и TLS не менялись; APK и GitHub Release не публиковались. `мобильное приложение.txt` сохранён.

Commit отчёта Stage 76 создаётся отдельно, без переписывания Stage 75.

Источники: `docs/stages/stage64-parameter-catalog.json`, Stage 62/64/66/71 отчёты, `server/domain/extended_register_map.py`, `server/services/stage65_activation.py`, `server/services/deye_polling_service.py`, upstream `maxbanton/hass-deye-local` v0.7.0 @ `8658e860` (`models.py`, MIT, только как справочник).
