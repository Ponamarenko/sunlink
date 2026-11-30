# Stage 67 — Production READ-ONLY Telemetry Activation

Дата: 2026-11-30. База: `d8e93934e84564fe57070ff6420ad12e2c353859` (Stage 66).
Пользователь дал явное разрешение на production-изменения, deployment кода Stage 61–66, изменение feature flags и перезапуск backend. Разрешение **не** распространялось на Modbus-записи и изменение конфигурации инвертора — они не выполнялись.

## 1. Исходное состояние production

- Сервис `sunlink-https.service`: `active`, WorkingDirectory `/opt/sunlink/backend-stage25b1`, EnvironmentFile `/etc/sunlink/sunlink-https.env`.
- На сервере была развёрнута **до-Stage61** копия: `deye_gateway.py` без `telemetry_hub.py`, `stage65_activation.py`, `stage66_validation.py`; флагов `SUNLINK_TELEMETRY_*` в конфигурации не было.
- `SUNLINK_DATA_SOURCE=deye_modbus`, `SUNLINK_ENABLE_MODBUS=1`, `SUNLINK_MODBUS_HOST=192.168.25.15`, `SUNLINK_PHYSICAL_POLL_INTERVAL=30`.
- Legacy `SUNLINK_EXTENDED_POLLING=1` читал 23 адреса, включая конфликтные `175`, `191`, `192`.

Перед изменениями созданы backup-копии с timestamp:
`/opt/sunlink/backend-stage25b1.stage67-bak-20261130081929` и `/etc/sunlink/sunlink-https.env.stage67-bak-20261130081929` (права 0600). Содержимое `.env`, сертификаты и секреты в отчёт не выводились.

## 2. Выполненные изменения

1. Залиты только Python-исходники Stage 61–66 (38 файлов) в `/opt/sunlink/backend-stage25b1`. `.env`, SQLite, TLS-файлы, `config.yaml`, тесты и `__pycache__` не перезаписывались.
2. В EnvironmentFile выставлены:

| Флаг | Значение |
|---|---|
| `SUNLINK_TELEMETRY_PV` | `true` |
| `SUNLINK_TELEMETRY_GRID` | `true` |
| `SUNLINK_TELEMETRY_ENERGY` | `true` |
| `SUNLINK_TELEMETRY_LOAD` | `false` |
| `SUNLINK_STAGE64_EXTENDED` | `false` |
| `SUNLINK_EXTENDED_POLLING` | `false` (был `true`) |

`SUNLINK_STAGE64_EXTENDED` оставлен выключенным. Legacy extended polling отключён, потому что он читал конфликтные `175/191/192`; три новых флага полностью покрывают разрешённые адреса PV/Grid/Energy.
3. Проверен `compileall` и выполнена перезагрузка только существующего сервиса `sunlink-https.service` (без второго unit/процесса).

## 3. Подтверждённая конфигурация после активации

- `systemctl is-active sunlink-https.service` → `active`, `SubState=running`.
- В логах: `Production pipeline attached: deye_modbus, registers=[184]`; `Stage 65 groups attached to existing poller: [109, 110, 111, 112, 113, 114, 186, 187, 188, 108, 96, 150, 70, 71, 72, 74, 76, 77]`.
- `ps -eo pid,args | grep deye_gateway.py` → **один** процесс (`13915`).
- `/api/telemetry/quality`: `active_registers=[184]`, `extended_polling.jobs=18`, `errors=[]`, `last_error=None`, `missed_cycles=0`, `stale=false`.
- Конфликтные адреса `169`, `175`, `178`, `90/91`, `182`, `189`, `190/191`, `192`, TOU `248–279`, BMS и battery modules в очередь **не попали**.

## 4. Реальные полученные значения

REST `/api/telemetry/full` после ~150 с работы (время UTC):

| Группа | Параметр | Значение | Timestamp |
|---|---|---:|---|
| PV | `pv1_voltage` | 292.6 V | 06:22:31 / carried into 06:23:31 snapshot |
| PV | `pv1_current` | 0.5 A | 06:22:31 |
| PV | `pv1_power` | 163.0 W | 06:23:31 |
| PV | `pv2_voltage` | 304.8 V | — |
| PV | `pv2_power` | 94.0 W | — |
| PV | `pv3_voltage` | 261.9 V | — |
| PV | `pv3_power` | 77.0 W | — |
| PV | `pv.total_power` | 334.0 W | 06:23:31 (calculated) |
| PV | `pv.daily_energy` | 0.2 kWh | — |
| PV | `pv.total_energy` | 792.2 kWh | — |
| Grid | `grid.voltage_l1` | 75.8 V | обновлён в 06:24:02 |
| Grid | `grid.import_energy` | 20.4 kWh | 06:22:31 |
| Grid | `grid.export_energy` | 0.0 kWh | 06:22:31 |
| Energy | `battery.daily_charge_energy` | 12.3 kWh | обновлён в 06:24:02 |
| Energy | `battery.daily_discharge_energy` | 2.2 kWh | обновлён в 06:24:02 |
| Battery | `battery.soc` | 96.0 % | 06:20:30 → 06:23:31 → 06:24:02 |

Значения меняются между опросами (например PV1 power 125 Вт до активации → 163 Вт после), то есть это реальные FC03-чтения, а не закэшированные demo-данные. Ночная генерация мала — это нормальное физическое состояние, подмены нулями не было.

## 5. REST ↔ WebSocket согласованность

- WS handshake: `HTTP/1.1 101 Switching Protocols`.
- Кадр: `type=live_data`, `sequence=8`, `timestamp=2026-11-30T06:24:02.101346+00:00`, `status.stale=false`, `connection_status=true`.
- `status.updated_fields` содержал `battery_soc`, `grid_voltage_l1`, `daily_battery_charge`, `daily_battery_discharge`, `total_pv_energy_low`; `status.stale_fields` — поля, прочитанные в более раннем цикле (`pv1_voltage`, `pv1_current`, `daily_grid_import`, `daily_grid_export`, DWORD-счётчики).
- Примеры per-field метаданных в WS: `battery_soc` → `carried_over=false`, `origin=active_poll`; `pv1_power=163.0`, `carried_over=true`, `timestamp=06:23:31`; `grid_voltage_l1=75.9`, `carried_over=false`, `origin=extended_poll`.
- REST full и WS отдают одинаковые значения и единицы; sequence монотонен. `carried_over` честно показывает, что поле не читалось в текущем цикле, хотя envelope timestamp новый.

## 6. Проверки безопасности

- `SOC` продолжает обновляться каждые ~30 с в рамках активного регистра 184, не блокируется расширенными заданиями.
- Ни одного FC06/FC16 или иного write-вызова не выполнялось; конфигурация инвертора не менялась.
- Второй Modbus-клиент/poller/процесс не создан; REST и WS по-прежнему читают только snapshot.
- В логах за 10 минут нет ошибок, timeout и исключений Modbus.
- Настройки Ebyte, MikroTik, firewall, NAT, DNS, TLS и сеть не изменялись.
- APK и GitHub Release не публиковались; Android UI в этом этапе не менялся.

## 7. Изменённые файлы и commit

- Production: заменены Python-исходники backend на код commit `d8e9393` (Stage 66) и обновлён `/etc/sunlink/sunlink-https.env` (только feature flags). Backup-пути указаны в §1.
- Репозиторий: добавлен только этот отчёт `docs/stages/stage67-production-activation.md`; код Stage 61–66 уже был закоммичен ранее.
- Commit отчёта создаётся в `main`, hash сообщается в финальном ответе.

## 8. Итог

Активация выполнена: реальные PV, Grid и Energy значения поступают в production backend и передаются через REST/WS с корректными timestamp, `carried_over`, `stale` и sequence. SOC работает. Конфликтные адреса не опрашиваются. Единственный владелец Modbus сохранён. Следующий этап — подключение этих данных к экранам Android (Stage 68) — в рамках Stage 67 **не выполнялся**.
