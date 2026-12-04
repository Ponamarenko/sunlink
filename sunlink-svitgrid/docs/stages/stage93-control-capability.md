# Stage 93 — Deye Inverter Control Capability (read-only foundation)

База: `326b690` (Stage 92). Production **не менялся**: `.env`, auth, systemd, Modbus/polling, инвертор, Web dist на сервере — без изменений. APK и Web не публиковались.

## 1. Инвентаризация управления

Источники: `stage62-parameter-catalog.json` (111 параметров, из них write-регистры), `stage64-parameter-catalog.json` (96 read-only; 52 `excluded_rw_controls`), `docs/modbus-register-map.md`, `docs/research/third-party-deye-mqtt-mcp-projects.md`, `stage91-telemetry-visibility.md`.

**11 предполагаемых команд** (3 legacy config + 8 TOU):
- `config.max_solar_power_limit` 230, FC06, uint16, ×1, W, 0–12000 — CODE_ONLY/UNKNOWN, legacy gateway, риск high.
- `config.max_charge_current` 232, FC06, uint16, ×1, A, 0–200 — CODE_ONLY/UNKNOWN, high.
- `config.max_discharge_current` 233, FC06, uint16, ×1, A, 0–200 — CODE_ONLY/UNKNOWN, high.
- `tou.global_enable` 248, FC06, uint16 bitfield, 0–255 — CONFLICT (V118 bit0+bits1–7 weekdays vs legacy 0/1), high.
- `tou.time_1` 250 (слоты 250–255), FC06, uint16 HHMM, 0–2359 — CONFLICT, medium.
- `tou.power_1_or_soc_legacy` **256**, FC06, uint16, «W or %», CONFLICT, **critical**: legacy ⇒ SOC@256; kbialek/V118/MarkLabs ⇒ Power@256 и SOC@268. Разница в 1 адрес не согласовать.
- `tou.power_2_or_legacy` 257, FC06, uint16, W, CONFLICT, critical.
- `tou.power_3_or_grid_charge_legacy` 258, FC06, uint16, «W or flag», CONFLICT, critical (legacy grid_charge_1 vs V118 power point 3).
- `tou.voltage_1` 262 (262–267), FC06, uint16 ×0.01 V, INDEPENDENT_SOURCE, high.
- `tou.soc_1` **268** (268–273), FC06, uint16 ×1 %, INDEPENDENT_SOURCE, high.
- `tou.enable_1` 274 (274–279), FC06, uint16 bitfield, INDEPENDENT_SOURCE, high.

Семейная карта SG02LP1 и даже независимые реализации **не являются подтверждением именно AM3**. Официальный Modbus Protocol для AM3 не найден. Unit ID на шине не подтверждён.

## 2. Матрица возможностей

| Уровень | Команд | Решение |
|---|---:|---|
| CONFIRMED_MODEL | **0** | разрешённых к реализации нет |
| CONFIRMED_FAMILY | **0** | разрешённых к реализации нет |
| INDEPENDENT_SOURCE | 3 | только просмотр; требуется физическая проверка на AM3 |
| CONFLICT | 5 | запрещено до снятия конфликта (особенно 256/268) |
| UNKNOWN (CODE_ONLY в Stage 62) | 3 | запрещено permanently |

Разрешено к дальнейшей реализации: **ни одной**. Требует проверки: 3 INDEPENDENT_SOURCE. Запрещено: 8 (5 CONFLICT + 3 UNKNOWN).

## 3. Реализованные read-only компоненты

**Backend**
- `server/control_capability.py` (new): `ControlCapability` (адрес, FC, тип, масштаб, диапазон, confidence, source, risk, note), `CONTROL_CATALOG` (11 записей), `CONTROL_ALLOWLIST = frozenset()` (пустой), `ControlService`, `ControlRejected`, аудит ring-buffer (timestamp/initiator/capability/result/detail, 200 записей, lock).
- `validate()` отклоняет неизвестный id, не-allowlisted команду, нечисловое/нефинитное значение и выход за диапазон.
- `execute()` **всегда** бросает `ControlRejected("Modbus writes are disabled")` и пишет аудит. Модуль не импортирует и не инстанцирует Modbus-клиент (тест проверяет отсутствие `write_register`, `read_holding_registers`, `sendall`, `ModbusTcpTransport` в исходнике).
- `deye_gateway.py`: `GET /api/control/capabilities` и `GET /api/control/audit` (под `require_api_key`, как остальные защищённые GET), без единого POST/PUT/PATCH/DELETE для Control. **Найден и исправлен баг регистрации:** новые маршруты и catch-all Stage 86 изначально оказались после `if __name__ == "__main__"` — при реальном запуске uvicorn они не регистрировались (в TestClient работали). Перенесены перед блоком запуска; повторно проверено на живом процессе (`openapi.json` содержит оба Control-пути, `POST /api/control/execute` → 404 JSON).
- `tests/test_control_capability.py` (new, 11 тестов): матрица, пустой allowlist, отклонение неизвестного регистра и не-allowlisted команды, execute→reject+audit, конфликт 256/268, отсутствие write-кода в модуле, GET-API, отсутствие command-endpoint, неизменность health/telemetry.

**Web**: `src/control.js` (new, та же матрица, `canExecute() === false`), вкладка `Control` в `dashboard.js` (10-я), view-only таблица с колонками адрес/FC/тип/ед./масштаб/диапазон/подтверждение/ризик/примечание, баннер «Запис заборонено», 0 кнопок. `styles.css`, `tests/control.test.js` (new, 5 тестов, включая сверку с Kotlin).

**Android**: `ui/redesign/ControlCatalog.kt` (new, те же 11 команд и 5 уровней), `ui/redesign/ControlScreen.kt` (new, только просмотр, без кнопок), маршрут `control` в `SvitGridApp.kt` и пункт меню в `MoreScreen.kt`, `ControlCatalogTest.kt` (new, 4 теста). Для соблюдения существующего Stage 42-теста («android sources contain no modbus client») из Kotlin-исходников убраны литеральные коды write-функций — в UI они формируются как `FC0${cap.fc}`.

## 4. Безопасность

Никаких FC06/FC16-вызовов, write_register/write_registers, ModbusTcpTransport в Control-слое. Второй клиент/poller не создан: единый владелец — DeyePollingService, расписание `[186,108,96,70]` и reg 184 не меняется. Никаких изменений инвертора, Ebyte, MikroTik, `.env`, TLS, auth. Журнал аудита пишется только в память, не в Modbus. Повторное выполнение невозможно — выполнение запрещено на уровне архитектуры.

## 5. Тесты и сборка

| Набор | Результат |
|---|---|
| Backend `unittest discover` | **520/520 OK** (было 509; +11) |
| Web `npm test` | **68/68** (было 63; +5) |
| Android `:app:testDebugUnitTest` | **347/347** (было 343; +4) |
| `npm run build` | `web/dist` — 11 файлов (добавлен `control.js`) |
| `:app:assembleDebug` | BUILD SUCCESSFUL |

**APK (debug, не публиковался):** `/tmp/opencode/stage93/sunlink-stage93-debug.apk`, SHA-256 `b7a246372e77498b3fcf9480813663df8c5fde21747a70ee3a43deb0bd517491`.

## 6. Браузерная проверка (локальный demo, не production)

Playwright Chromium, desktop 1440×980 и mobile 390×844: 10 вкладок, Control открывается, 11 строк матрицы, баннер «Запис заборонено», конфликт SOC@256/Power@256/SOC@268 показан, **0 кнопок** в разделе, 0 JS-ошибок. Скриншоты: `/tmp/opencode/stage93-desktop-control.png`, `/tmp/opencode/stage93-mobile-control.png`.

Живой локальный backend (demo, `18800`) после исправления регистрации маршрутов: `GET /api/control/capabilities` → 11 capabilities, counts `{MODEL:0, FAMILY:0, INDEPENDENT:3, CONFLICT:5, UNKNOWN:3}`, `allowlist_size 0`, `writes_enabled false`; `POST /api/control/execute` → 404 JSON. Demo-данные не выдаются за реальные: это локальная проверка UI/API.

## 7. Что нужно для реального управления

1. Официальный Modbus Protocol / Register Map для **SUN-12K-SG02LP1-EU-AM3** (не family SG02LP1) либо физическая верификация каждого регистра на конкретном инверторе в read-only режиме с сверкой с экраном.
2. Разрешить конфликт 256 vs 268 (SOC/Power) и semantics 248/258.
3. Подтвердить unit ID на шине.
4. Проектирование command-path через единственного владельца Modbus с блокировкой concurrent polling, таймаутом, проверкой состояния до/после и `require_api_key`; только после этого можно добавить запись в `CONTROL_ALLOWLIST` и включить кнопки в UI.
5. Отдельное разрешение владельца на Modbus-записи и deployment.

**Rollback:** `git revert` commit'а Stage 93; production не менялся.

**Статус: READY (repo-only).** Архитектура управления подготовлена, но ни одна команда не может быть выполнена — пользователь получает честную матрицу возможностей и защиту от случайной записи.
