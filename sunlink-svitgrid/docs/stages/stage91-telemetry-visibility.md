# Stage 91 — Complete Telemetry Visibility & Polling Reliability

База: `56537a1` (Stage 90). Production **не менялся**: `.env`, backend, systemd, Modbus/polling, Android на устройстве, TLS/DNS — без изменений; API auth не включалась, APK/Web не публиковались.

## 1. Аудит: каталог ↔ реальность

| Уровень | Число | Комментарий |
|---|---:|---|
| Записей в `stage64-parameter-catalog.json` | **96** | 57 inverter + 39 battery module; `excluded_rw_controls` 52 — write-контролы не трогались |
| `CONFIRMED_MODEL` | 5 | для этой модели |
| `CONFIRMED_FAMILY` | 16 | family SG02LP1 |
| `INDEPENDENT_SOURCE` | 13 | hass-deye-local (MIT), без физической верификации |
| `CONFLICT` + `UNKNOWN` | **23 + 39 = 62** | не отображаются как реальные значения |
| Реально читаемых числовых полей в `/api/telemetry/full` (аудит 09:0x) | **23** | origin `active_poll` / `extended_poll` / `calculated` |
| То же поле в браузерной проверке 09:23 | **26** | часть полей заполнилась последующими циклами |
| Отображается в Web (All Parameters) | **26** (реальные данные) / 10 (demo) | все поля snapshot, включая статус и источник |
| Отображается в Android (All Parameters) | те же поля | единый каталог `ParameterCatalog.kt` |

Категории каталога: Inverter, Solar/PV, Battery, Grid, Load, Energy, Temperature, Status, System — 9. Адрес, тип, unit, scale, source и confidence каждой записи остаются в `docs/stages/stage64-parameter-catalog.json`; уровень подтверждения **не повышался** на основании похожих моделей.

Не активировались дополнительные Modbus-задания: 62 из 96 записей имеют `CONFLICT`/`UNKNOWN`, а подтверждённые избыточные (`today_production`, `battery_soc` и др.) уже читаются существующими блоками `[186,108,96,70]` и активным регистром 184 под другими именами. Включение всего каталога вслепую увеличило бы нагрузку на Ebyte и нарушило ограничение Stage 91. Расширение возможно только после физической верификации конкретных регистров — в отчёте это зафиксировано как оставшееся действие.

## 2. Modbus-ошибки Stage 90: причина и исправление

На production за ~445 циклов: `error_count 8`, `failed_cycles 3`, `last_error: reg 184: no response before timeout; reg 108: byte count 2 != 14; reg 96: byte count 2 != 4; reg 70: transaction id 1578 != 1767`.

Причина (по коду `modbus/modbus_tcp_transport.py` + метрикам `extended_polling`): адаптер Ebyte TCPиногда отдаёт **устаревший ответ от предыдущего запроса**, который уже не дождался ответа в timeout (3 с, `max_duration_ms ≈ 3003` у блоков 186/108/96). Такой ответ имеет:
- старый `transaction id` (1578 вместо 1767 — разница ~189 запросов);
- `byte count = 2` (один регистр, как у запроса 184) вместо ожидаемых 14/4 для блоков из 7/2 регистров.

Это **не конкурентный Modbus-клиент** (процесс один, владелец один), не FC06/FC16 и не ошибка polling-логики. Второй клиент не создавался.

Исправление (минимальное, repo-only):
- `StaleReplyError` — отдельный тип для несовпадения TID/byte count; данные из такого ответаникогда не берутся;
- `ModbusTcpTransport.STALE_REPLY_RETRIES = 1` — **один** повтор только на свежем TCP-соединении с новым TID; timeout/disconnect/protocol-ошибки не ретрайтся;
- счётчики `stats()`: `requests`, `stale_reply_discards`, `stale_reply_retries`, `stale_reply_recovered` — ошибка не маскируется обнулением, отброшенный stale-ответ учитывается;
- если повтор тоже получает stale-ответ — ошибка пробрасывается как раньше.

Тесты в `tests/test_stage20_polling_engine.py`: восстановление после stale ответа (byte count 2→14), исчерпание retry с сохранением `StaleReplyError`, счётчики, `timeout` не ретрайтся.

## 3. Единый каталог Web и Android

Новые файлы:
- `web/src/parameters.js` — 9 групп, 6 статусов, `groupOf`/`statusOf`/`unitOf`/`availableOf`/`catalogRows`/`filterRows`; reg 150 (`grid.voltage_l1`) помечен «Перевіряється»;
- `app/.../ui/redesign/ParameterCatalog.kt` — те же 9 групп, те же 6 статусов, та же группировка;
- `web/styles.css` — поиск и category chips.

Web `All Parameters`: поиск по названию/идентификатору/единице, фильтр по 9 категориям, колонки «Параметр / Значення / Статус / Джерело / Оновлено». Отсутствующее значение — «Недоступно» (не 0), неподтверждённый регистр — «Перевіряється» и не показывает число. Обновление значений при WS-кадре идёт точечно через `data-live="param:<path>"` — полная перерисовка `#app` не происходит.

Android `All Parameters`: сохранён существующий поиск, добавлены chips категорий, строка показывает значение + статус из единого каталога; `ParamItem` сделан `internal`, локальный `ParamGroupKey` заменён общим.

## 4. Изменённые файлы

- Backend: `modbus/modbus_tcp_transport.py`, `tests/test_stage20_polling_engine.py`.
- Web: `src/parameters.js` (new), `src/dashboard.js`, `styles.css`, `tests/parameters.test.js` (new).
- Android: `ui/redesign/ParameterCatalog.kt` (new), `ui/redesign/AllParametersScreen.kt`, `app/src/test/.../ParameterCatalogTest.kt` (new).
- Docs: `docs/stages/stage91-telemetry-visibility.md`.

## 5. Тесты и сборка

| Набор | Результат |
|---|---|
| Backend `unittest discover` | **509/509 OK** (было 507) |
| Web `npm test` | **63/63 PASS** (было 58; +5) |
| Android `:app:testDebugUnitTest` | **343/343 PASS** (было 338; +5) |
| `npm run build` | `web/dist` — **10 файлов** (добавлен `parameters.js`) |
| `:app:assembleDebug` | BUILD SUCCESSFUL |

**APK (debug, не публиковался):** `/tmp/opencode/stage91/sunlink-stage91-debug.apk`
SHA-256 `aa36a330a1456c179a30a83d933dd0528e2e704ad105d66309a46bfca4ffb009`
(дубликат `app/build/outputs/apk/debug/app-debug.apk`), versionCode 83 / 2.58.0.

## 6. Реальная браузерная проверка

Playwright Chromium 131. Локальный backend с **новой** сборкой (demo) — desktop 1440×980 и mobile 390×844: 10 категорийных кнопок, поиск `soc` → 1 строка, фильтр Solar → 4 строки, **0 перезаписей `innerHTML` `#app` за 34 с WS-кадров**, 0 ошибок консоли.

Отдельно проверено на **реальных production-данных** без деплоя: REST-ответы `https://sunlink.pp.ua:9443/api/*` подставлены в браузер через `page.route` (браузер видит same-origin localhost, CORS не нужен) — All Parameters показал **26 строк** с source `extended_poll` / `calculated`, 0 ошибок. Скриншот: `/tmp/opencode/stage91-real-all-parameters.png`. Demo-скриншоты: `/tmp/opencode/stage91-{desktop,mobile}-all-parameters.png`.

Ограничение честно: полноценного E2E «новая сборка на production origin» не было — production Web остаётся Stage 89 до отдельного разрешения.

## 7. Регрессии Stage 88–90

- `fetch.bind(globalThis)` на месте (тест и браузер: кнопка «Перевірити» без ошибки).
- Premium Dashboard 89 разрушен: 9 вкладок, SOC-ring, схема потоков, точечные обновления — тесты 58 остальных зелёные.
- Stage 90 same-origin раздача не менялась; новая сборка совместима с backend Stage 87 (`/app` и ассеты читаются с диска).
- Android: auth + Keystore, WS, polling — без изменений, 343 теста зелёные.

## 8. Что осталось до production

1. Скопировать 10 файлов `web/dist` в `/opt/sunlink/backend-stage25b1/web/dist/` (backup по образцу Stage 90), сверить SHA256. Backend менять не нужно.
2. Обновить Android через установку Stage 91 APK (только по разрешению), проверить All Parameters на устройстве.
3. Развернуть Modbus stale-reply фикс на production **отдельно** (backend-изменение) — с backup и перезапуском `sunlink-https.service`, по отдельному разрешению. Пока production работает прежний транспорт; ошибки не маскируются.
4. Физическая верификацияуровня CONFLICT/UNKNOWN регистров — только после неё можно расширять набор читаемых параметров.

**Rollback:** git revert; на production — восстановить `web/dist` из backup Stage 90 / backend из backup Stage 87.

**Статус: READY (repo-only).** Пользователь получает 26 реальных параметров с статусом, источником и временем в Web и тот же каталог в Android; фоновые ошибки Modbus имеют найденную причину и минимальное исправление с честной диагностикой.
