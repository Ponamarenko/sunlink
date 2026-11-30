# Stage 68 — Android Live Telemetry Integration

База: `f56157b73ef9d28e54b585642580fe2816110c99` (Stage 67).
Production backend, `.env`, feature flags, Modbus polling, инвертор, Ebyte и сеть не изменялись. APK и GitHub Release не публиковались.

## 1. Фактически подключённые экраны

Все перечисленные экраны уже используют единый `MainViewModel.fullTelemetry` / `uiState` и получают данные через `TelemetryHub → REST/WS → DTO → Repository → ViewModel`. Нового сетевого стека, polling-циклов на экран и дублирующих маршрутов не создано.

| Экран | Реальные поля Stage 67 | Источник |
|---|---|---|
| Home | Battery SOC, PV total power, PV daily energy, заряд/разряд батареи, grid import/export, connection status + stale | `/api/telemetry/full`, `/ws` |
| PV / Солнце | PV1–3 voltage/current/power, PV total power, daily PV energy, total PV energy | `/ws`, `/api/telemetry/full` |
| Grid | Grid import/export energy; voltage помечен «Перевіряється»; power/frequency/current — «Недоступно», пока нет достоверных данных | `/ws`, `/api/telemetry/full` |
| Battery | SOC, daily charge/discharge, total charge/discharge; voltage/current/power/temperature остаются null, если сервер их не отдаёт | `/ws`, `/api/telemetry/full` |
| Energy Flow | PV → Load по реальной PV power; battery direction и grid direction скрываются, если нет достоверных power | `/ws`, `/api/telemetry/full` |
| Energy | Daily generation, battery charge/discharge, grid import/export | `/api/telemetry/full` |
| All Parameters | все реально переданные поля с unit/confidence/carried_over/stale; `grid.voltage_l1` — «Перевіряється» | `/api/telemetry/full` |

## 2. Реальные значения Stage 67, которые теперь видны приложению

- SOC `96.0 %` (регистр 184, origin `active_poll`).
- PV1 `292.6 V`, `0.5 A`, `163 W`; PV2 `304.8 V`, `94 W`; PV3 `261.9 V`, `77 W`; total `334 W` (`calculated`); daily `0.2 kWh`; total `792.2 kWh`.
- Grid import `20.4 kWh`, export `0.0 kWh`.
- Battery daily charge `12.3 kWh`, discharge `2.2 kWh`, total charge `681.1 kWh`, total discharge `645.5 kWh`.

Все значения сохраняют свои исходные timestamp; `carried_over` показывает, что поле прочитано в более раннем цикле. Stale приходит из `status.stale` и не подменяется «свежим» из-за sequence.

## 3. Проблема Grid voltage

Production вернул `grid_voltage_l1 = 75.8 V` из регистра 150, хотя в таблице конкретной модели для того же регистра указано ~231.7 V. Произвольный коэффициент не применялся. В Android добавлено состояние `isUnverifiedGridVoltage()`:

- `GridScreen` не считает voltage_l1 признаком наличия Grid-телеметрии и отображает **«Перевіряється» / «Не підтверджено масштаб»** вместо числа;
- `AllParametersScreen` показывает тот же статус и не печатает 75.8 V как достоверное значение;
- остальные Grid-счётчики (import/export) продолжают работать нормально.

## 4. Что осталось недоступным

- Grid power/frequency/current — конфликтные или не активированные адреса (169/79/192/164); честно «Недоступно».
- Load power — 178 не активирован; на экране остаётся «—».
- Battery voltage/current/power/temperature — после отключения legacy extended polling сервер их не отдаёт; честно «—».
- TOU, BMS, battery modules, 52 R/W — вне объёма Stage 68.

## 5. Изменённые файлы

1. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/TelemetryHelpers.kt` — helper `isUnverifiedGridVoltage()`.
2. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/GridScreen.kt` — честное состояние для reg 150.
3. `app/src/main/java/com/sunlink/svitgrid/ui/redesign/AllParametersScreen.kt` — тот же статус в каталоге.
4. `app/src/test/java/com/sunlink/svitgrid/integration/Stage68AndroidTelemetryTest.kt` — новый, 5 тестов.
5. `docs/stages/stage68-android-telemetry.md` — этот отчёт.

Paparazzi-эталоны обновлены только для действительного изменения Grid/All Parameters (если применимо).

## 6. Тесты

`./gradlew testDebugUnitTest --offline` — **310/310 PASS** (Stage 67: 305/305; +5 новых Stage 68). Paparazzi-эталоны не менялись: в preview-fixtures нет достоверного `grid.voltage_l1`, поэтому визуальный baseline остался прежним. Два тестовых прогона выявили неверную ожидаемую строку `origin` в новом fixture и обращение к отсутствующей категории `load`; оба исправлены, финальный прогон зелёный.

Новые проверки: реальные production-значения доходят до ViewModel и domain model; единицы V/A/W/kWh; `grid.voltage_l1` помечен как неподтверждённый; carried_over ≠ stale ≠ null; not polled поля остаются null; неполный WS кадр не стирает REST-состояние.

## 7. Ограничения

Production backend и flags не трогались; новых Modbus-адресов и FC06/FC16 не было; второго poller/client не создавалось; инвертор, Ebyte, MikroTik, TLS и сеть не менялись; APK/Release не публиковались. `мобильное приложение.txt` сохранён. Stage 69 не создаётся; следующий шаг — отдельное согласование сборки APK и GitHub Release.

Commit Stage 68 создаётся после отчёта; hash сообщается в финальном ответе.
