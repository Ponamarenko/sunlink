# Stage 94 — Deye AM3 Register Map Verification

База: `269b9b4` (Stage 93). Production, `.env`, auth, Modbus, Web, Android, APK — **не менялись**. FC06/FC16 и пробные записи не выполнялись.

## 1. Результат поиска первичных источников

Найден **официальный User Manual именно для AM3**: `SUN-(5-12)K-SG02LP1-EU-AM3`, V3.3.0, document `30240301003929`, создан `2026-05-18`, загружен на сайт Deye `2026-05-19`, 55 страниц, URL и SHA-256 (`a022c038…992b6c8`) — в `docs/research/deye-am3-official-evidence.md`; извлечённые релевантные страницы — `docs/research/deye-am3-manual-extract.txt`.

Обложка явно перечисляет `SUN-12K-SG02LP1-EU-AM3` — применимость к нашей модели подтверждена. Manual описывает RS485, `Modbus SN` (parallel 01/02/03), LCD-меню `Max A Charge`, `Max A Discharge`, `Grid Charge`, `Time Of Use` со SLOT-SOC. **Но в 55 страницах нет ни одного регистра, функции FC или масштаба.**

Официального Modbus Protocol / Register Map для AM3 на сайте Deye не найдено: проверены `/download/product-manual/`, `/download/product-2/`, `/download/company-documents-brand-resources/`, `/download/marketing-resources/` и страница продукта. Там есть только RS485-мануал для другой модели и мануалы счётчиков Eastron. `websearch` был недоступен (HTTP 401), поиск сделан прямыми запросами к сайту Deye и GitHub API.

## 2. Обновлённая матрица 11 команд (Stage 93 → Stage 94)

| Команда | Адрес | Источник адреса | Stage 93 | Stage 94 | Изменение статуса |
|---|---:|---|---|---|---|
| `config.max_solar_power_limit` | 230 | legacy gateway | UNKNOWN | **UNKNOWN / CONFLICT-по-назначению** |независимый источник: 230 = grid charge current; max solar power есть только у LP3. Одинаковый адрес ≠ одинаковое назначение. |
| `config.max_charge_current` | 232 | legacy gateway | UNKNOWN | **UNKNOWN** |независимый источник: 210 (0x00D2), не 232. |
| `config.max_discharge_current` | 233 | legacy gateway | UNKNOWN | **UNKNOWN** |независимый источник: 211 (0x00D3), не 233. |
| `tou.global_enable` | 248 | family + legacy | CONFLICT | CONFLICT (уточнено: hass-deye-local `mask=0x0001`, kbialek/V118 — bit0 + weekdays) | нет повышения |
| `tou.time_1` | 250 | family, 3 источника | CONFLICT | CONFLICT (6 слотов 250–255 подтверждены как блок, но не для AM3) | нет |
| `tou.power_1_or_soc_legacy` | 256 | legacy vs family | CONFLICT critical | **CONFLICT critical**; kbialek + hass-deye-local: `0x0100 = Power 1`; SOC 1 = `0x010C = 268`; legacy: SOC@256 | нет |
| `tou.power_2_or_legacy` | 257 | legacy vs family | CONFLICT critical | CONFLICT critical (family: Power 2) | нет |
| `tou.power_3_or_grid_charge_legacy` | 258 | legacy vs V118 | CONFLICT critical | CONFLICT critical (family: Power 3; legacy: grid_charge_1) | нет |
| `tou.voltage_1` | 262 | independent | INDEPENDENT_SOURCE | INDEPENDENT_SOURCE (kbialek + hass-deye-local ×0.01 V, 262–267) | нет |
| `tou.soc_1` | 268 | independent | INDEPENDENT_SOURCE | INDEPENDENT_SOURCE (268–273, оба независимых источника; legacy использовал 256) | нет |
| `tou.enable_1` | 274 | independent | INDEPENDENT_SOURCE | INDEPENDENT_SOURCE (274–279; hass-deye-local bit0 grid / bit1 gen) | нет |

Итог: **CONFIRMED_MODEL 0, CONFIRMED_FAMILY 0, INDEPENDENT_SOURCE 3, CONFLICT 5, UNKNOWN 3** — матрица Stage 93 не ослаблена и не расширена. Ни один адрес не повышен только потому, что совпадает в нескольких картах: все карты — family-level или legacy, а официальный AM3 register map отсутствует.

## 3. Дополнительные факты по AM3

- `hass-deye-local` явно отмечает: на `SUN-10K-SG02LP1-EU-AM3` масштабы grid/CT/load power = 10 W и battery current = 0.1 A отличаются от документальных AM2 (1 W / 0.01 A). Значит даже масштабы family-карты требуют физической проверки на AM3.
- `Modbus SN` в официальном мануале — адрес в **параллельной** системе (master 01, slaves 02/03). Перед любым опросом надо убедиться, что inverter standalone; иначе можно обратиться не к тому устройству.
- TOU-назначения из мануала (SOC-цели, grid charge, energy pattern) совпадают по смыслу с independent картой, но не дают адресов — подтверждением регистра это не является.

## 4. Готовность к управлению

**Не готова.** Разрешено к реализации: 0 команд. Для перехода нужны: официальный AM3 register map от Deye (запрос в §5 evidence doc) либо физическая read-only верификация по процедуре §4 evidence doc с сверкой значений LCD-меню; затем — отдельное разрешение на запись и проектирование command-path через единственного владельца Modbus. catalog/allowlist в Stage 93 остаётся пустым.

## 5. Тесты

Изменения только в документации — production-код, Web, Android и каталог возможностей не трогались. Для фиксации отсутствия регрессий запущены существующие наборы: backend **520/520**, Web **68/68**, Android **347/347** (без изменений). Ни FC06/FC16, ни пробных записей не выполнялось; второй Modbus-клиент не создавался.

## 6. Изменённые файлы и rollback

- `docs/research/deye-am3-official-evidence.md` (new) — источники, версии, даты, URL/SHA, запрос производителю, процедура проверки.
- `docs/research/deye-am3-manual-extract.txt` (new) — извлечённые страницы официального AM3 manual.
- `docs/stages/stage94-am3-register-evidence.md` — этот отчёт.

Rollback: `git revert` этого коммита. Production не изменялся.

**Вывод однозначный:** несмотря на найденный официальный мануал AM3, подтверждённой карты регистров для этой модели не существует; управление остаётся запрещённым, каталог команд остаётся read-only.
