# Stage 82 — Web Production Readiness & Backend Contract

База: `3925d10b9d2f1756e66d4307aa63b446e1dcf9c3` (Stage 81).
Только `web/`, тесты и документация. Production, backend, Android, `.env`, feature flags, Modbus и сеть не изменялись. Новых production API-запросов не делалось; для контрактов использованы уже сохранённые read-only capture-responses и исходный код backend.

## 1. Фактические REST/WS контракты

Источник: `sunlink-svitgrid/server/deye_gateway.py` и `services/history_service.py`.

| Endpoint | method/query | Успешный ответ | Ошибка |
|---|---|---|---|
| `/api/health` | GET | `status="ok"`, `read_only=true`, `source`, `connection_status`, `timestamp` | 500 (не используется UI) |
| `/api/telemetry/full` | GET | `source, timestamp, connection_status, stale, inverter_id, categories, sequence`; measurement: `raw_value, normalized_value, unit, confidence, quality, address, timestamp, verification, last_updated, origin, carried_over` | `HTTPException(500, detail=str(exc))` |
| `/api/telemetry/quality` | GET | `stale, known/available/unavailable_parameters, by_confidence, categories, active_registers, extended_polling, connection_status, last_success, last_error, missed_cycles, last_cycle_ms, cycles, failed_cycles, error_count, polling_state, sequence` | 500 JSON `{"detail": ...}` |
| `/api/history/series` | GET `parameter`, `period=24h\|7d\|30d`, optional `end` | `inverter_id, parameter, period, start, end, interval_seconds, unit, count, available_points, missing_points, points[{timestamp,value,gap,samples}]` | 400 ValueError / 500, JSON `{"detail": ...}` |
| `/api/telemetry/catalog` | GET | catalog items (`api_name`, address, confidence, production_allowed, ...) | 500 |
| `/ws` | WS upgrade | `live_data`: `data` (parameter→measurement), `status` (`updated_fields`, `stale_fields`, `stale`, `last_update`), `timestamp` цикла, `sequence`; close 1008 при лимите подписчиков | — |

**Авторизация:** backend не проверяет `X-API-Key` и не имеет auth-слоя (`deye_gateway.py` только CORS `*`). Web client отправляет ключ как опциональный client-side header; это **не** backend-авторизация. Пробел зафиксирован, backend менять запрещено.

## 2. Contract tests

Файлы `web/tests/fixtures/{telemetry-full,telemetry-quality,history-pv-24h}.json` — реальные capture-ответы, сохранённые read-only в Stage 67/77; новые запросы к production не выполнялись. `web/tests/contract.test.js` проверяет:

- mandatory-ключи full/quality/history, 10 категорий, полный набор measurement-полей;
- history points имеют timestamp, gaps represent `gap=true`/`value=null`; данные не агрегируются клиентом;
- WS frame, собранный из реальных значений full fixture, корректно мержится и сохраняет sequence/незатронутые поля;
- FastAPI error `{"detail": ...}` отображается в сообщении клиента без утечки API key;
- `/api/health` shape и `X-API-Key` header;
- production build использует относительные пути `./styles.css`, `./src/main.js`, без CDN.

## 3. Найденный дефект и исправление

`ApiClient.request()` ранее терял `detail` из FastAPI error, показывая только `HTTP <status> for <path>`. Исправлено: detail включается в сообщение, ключ не раскрывается. Регрессионный тест добавлен.

## 4. Безопасность и настройки (подтверждено тестами Stage 80/82)

- backend URL: только `http(s)://host[:port]`, без credentials/path/query/hash; `http→ws`, `https→wss`.
- `sessionStorage` для key, `localStorage` для URL; clear key убирает заголовок из будущих REST-запросов.
- ключ не в URL, не в error message, не в отчётах; старые async-ответы не перезаписывают новый UI (generation guard).
- XSS-экранирование, static build без внешних CDN/шрифтов/аналитики.

## 5. Production build

`npm run build` → `dist/` из 9 файлов: `index.html`, `styles.css`, `src/*.js`. Тесты, fixtures, README, `.env` и секреты не копируются. Ресурсы подключены относительными путями — размещение в корне сайта или подкаталоге не ломает пути. Новый web server / reverse proxy не вводился.

## 6. Браузерная доступность

Повторная проверка: Firefox 153.5.1esr присутствует, но `--headless --screenshot` снова завершился `RenderCompositorSWGL failed mapping default framebuffer` (без PNG). Другого automation-инструмента нет; тяжёлые зависимости не добавлялись. **Браузерная приёмка остаётся PARTIAL**: реальные визуальные ширины 360/390/430/1280, JS console, reconnect timing, CSV download, focus order и settings dialog не проверены в браузере.

## 7. Тесты и проверки

- `cd web && npm test` — **44/44 PASS** (Stage 81: 37/37; +7 contract).
- `cd web && npm run build` — BUILD OK; `dist/` проверен, удалён после проверки.
- `node --check` всех JS — SYNTAX_OK.
- Локальный HTTP smoke — `GET /` → 200.

## 8. Изменённые файлы

1. `web/src/api.js` — `getHealth()`, FastAPI `detail` в ошибке.
2. `web/tests/fixtures/telemetry-full.json`, `telemetry-quality.json`, `history-pv-24h.json`, `README.md` — новые реальные capture-фикстуры.
3. `web/tests/contract.test.js` — новый, 7 тестов.
4. `web/README.md` — backend contract, auth gap, Endpoint table.
5. `docs/stages/stage82-web-production-readiness.md` — этот отчёт.

## 9. Оставшиеся препятствия перед deployment

- Нет реальной браузерной приёмки (только DOM-level).
- Backend не имеет auth; если deployment в публичный доступ, требуется отдельное решение владельца (backend/gateway), не client-side key.
- Web deployment сам по себе не выполнялся и не разрешён этим этапом.

## 10. Подтверждение границ

Production, `.env`, feature flags, systemd, TLS/DNS/SQLite, Modbus, инвертор, Ebyte и MikroTik не менялись. FC06/FC16 и реальные Modbus-запросы не выполнялись. Android, APK и Release не затронуты. `мобильное приложение.txt` сохранён.

Commit Stage 82 создаётся после отчёта; hash сообщается в финальном ответе.
