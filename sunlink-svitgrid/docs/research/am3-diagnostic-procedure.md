# Stage 95 — AM3 read-only diagnostic session procedure

Инструмент: `modbus/am3_diagnostics.py` (библиотека), `DeyePollingService.attach_am3_diagnostics()`
(подключение к существующему владельцу), `scripts/am3_diagnostic_report.py` (офлайн-экспорт).

## Жёсткие правила

- Только FC03. FC04 в allowlist, но честно отвергается: единственный владелец — FC03-транспорт.
- Никаких FC06/FC16, write-команд и пробных записей. Настройки инвертора не меняются.
- Диагностика **выключена по умолчанию**; включается только локальным явным действием с `owner_action`.
- Unit ID только из `{1, 2, 3}`; **автоматического перебора нет** — оператор сам выбирает один адрес за раз.
- Один запрос = одно чтение, максимум 8 регистров, бюджет 24 запроса на сессию, последовательно под тем же `_cycle_lock`.
- Каждый блок read-only групп: 210–211, 230–233, 248–279 (разбито на 4×8), 256, 268. Группы **не** входят в production polling.
- Raw 16-bit слова сохраняются без масштаба/знака/интерпретации. SOC/мощность/ток не вычисляются.
- Ответ другого устройства не считается подтверждением нужного AM3 без сверки с LCD (Unit ID, режим, время).

## Подготовка

1. Письменное разрешение владельца на сессию; записать дату, имя оператора, версию прошивки.
2. Убедиться, что инвертор **standalone** (не master/slave в параллели). Если это parallel, `Modbus SN` из официального мануала = 01/02/03 — выбрать конкретный адрес осознанно.
3. **Остановить `sunlink-https.service`** явным действием: иначе в момент сессии был бы два активных Modbus-пользователя. Это локальная диагностическая операция; расписание polling в коде не меняется. После сессии сервис вернуть в работу.
4. Подготовить CSV для ручных LCD-наблюдений (шаблон ниже).

## Одна сессия (точная последовательность)

Выполнить на хосте с backend, от имени владельца, в каталоге backend:

```bash
cd /opt/sunlink/backend-stage25b1
sudo systemctl stop sunlink-https.service
sudo -u root /opt/sunlink/venv/bin/python - <<'PY' | tee /tmp/am3-session.json
import json
from data_source_config import DataSourceConfig
from services.production_pipeline import build_production_poller

cfg = DataSourceConfig.from_env()           # SUNLINK_ENABLE_MODBUS=1, SUNLINK_MODBUS_HOST=...
poller, client, transport = build_production_poller(cfg)
session = poller.attach_am3_diagnostics()   # существующий клиент + cycle lock, ВЫКЛЮЧЕН
session.enable("operator Ivan, 2026-12-05, local bench AM3")  # явное локальное включение

# 1) Проверка конкретного Unit ID (только выбранного, без перебора)
session.check_unit(1)

# 2) Конфликтные группы — только чтение, только выбранный Unit ID
session.read_group(1, "battery_current_limits")  # 210-211
session.read_group(1, "legacy_config")           # 230-233
session.read_group(1, "tou_power_256")           # 256
session.read_group(1, "tou_soc_268")             # 268
session.read_group(1, "tou_all")                 # 248-279 (4 bounded reads по 8)

print(session.export_json())
poller.close()
PY
sudo systemctl start sunlink-https.service
```

Если нужно проверить parallel-адрес 02 или 03 — повторить сессию с **одним** явно указанным `session.check_unit(2)` / `(3)` и такой же ручной сверкой; не запускать все три в одном автоматическом цикле.

## Сверка с LCD

Заполнить `lcd.csv` вручную во время сессии (значения с экрана инвертора, بدون изменения настроек):

```csv
timestamp,mode,lcd_label,lcd_value,unit_id,raw_value,address,conditions
2026-12-05T10:00:00Z,Battery first,Max A Charge,80,1,210,210,"LCD и чтение в пределах 30 с"
```

Колонки: дата/время, режим, подпись LCD, значение LCD, Unit ID, raw Modbus value, адрес, условия наблюдения.

## Экспорт отчёта (без Modbus)

```bash
python3 scripts/am3_diagnostic_report.py /tmp/am3-session.json \
  --lcd lcd.csv --out-json /tmp/am3-report.json --out-csv /tmp/am3-raw.csv
```

Отчёт содержит: все raw-слова и hex request/response, transaction ID, unit ID, адрес, количество, время, Отдельно посчитанные `timeout/disconnect/stale_reply/protocol_error`, повторяемость и стабильность по адресам, различия между Unit ID, LCD-наблюдения и level confidence `RAW_ONLY — no register semantics confirmed`.

## Что делать с результатом

Ни в коем случае не переносить raw-значения в рабочий каталог телеметрии и не повышать confidence до `CONFIRMED_MODEL` автоматически. Для каждой пары LCD ↔ raw зафиксировать: совпало ли значение, в каком масштабе, стабильно ли при повторе, не принадлежит ли другому Unit ID. Итог — новый evidence-документ (как Stage 94) и только после него решение об изменении каталога команд.
