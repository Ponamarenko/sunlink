# Stage 83 — Web/API Authentication (repo-only)

База: `fbfde34ec95ad8058ccf65e88e943cac6078bbb4` (Stage 82).
Реализация, не аудит. **Backend не разворачивался**, production не трогался: изменения в `server/` существуют только в репозитории. Web deployment не выполнялся. Новых запросов к production API не делалось.

## 1. Что реализовано

### Сервер (`sunlink-svitgrid/server/api_auth.py`, `deye_gateway.py`)

- `SUNLINK_API_KEY` (env). Если переменная не задана — auth **отключён**, и `/api/health` честно сообщает `auth_enabled: false`. Это сохраняет обратную совместимость с текущим production, где ключа нет.
- REST: dependency `require_api_key` на 15 GET-endpoints с данными (`/status`, `/api/inverters`, `/registers`, `/live`, `/api/live/raw`, `/api/telemetry/full`, `/api/telemetry/quality`, `/api/stats/summary`, `/api/telemetry/catalog`, `/api/measurements/*`, `/api/history/series`, `/weather`, `/forecast`). Сравнение через `hmac.compare_digest`. Открытыми остаются только `/`, `/api/health`, `/api/version`.
- WebSocket: браузер не умеет ставить кастомные заголовки на WS-handshake, поэтому ключ в URL не передаётся. Клиент с `X-API-Key` делает `POST /api/auth/ws-ticket` и получает одноразовый ticket (TTL 30 с, `secrets.token_urlsafe(24)`, in-memory, single-use). Ticket передаётся как WebSocket subprotocol `Sec-WebSocket-Protocol: sunlink-ticket.<token>`; сервер проверяет его до `accept()`, при отказе закрывает с кодом 1008. Ticket не логируется и не возвращается в телеметрии.
- `/api/health` дополнен `auth_enabled`, `api_key_env` (только имя переменной), `ws_ticket_ttl_seconds`. Секретов и телеметрии в health нет.
- Ошибки: `401 {"detail": "Invalid or missing API key"}` без эха ключа.

### Web client (`web/src/api.js`, `main.js`, `dashboard.js`)

- `ApiClient.request()` поддерживает `POST`; `getWsTicket()`; в ошибку добавлено поле `status`.
- `connect()`: при наличии ключа сначала получает ticket, затем открывает WS с subprotocol. `401/403` → состояние `unauthorized` с текстом «Неправильний API key», socket не открывается, повторных попыток нет (пока пользователь не сохранит настройки). Session guard (`sessionId`) отбрасывает поздние ответы после `stop()`/переподключения.
- `initialize()`: при `401/403` REST показывает «Неправильний API key» и **не** открывает WS.
- Settings dialog: кнопка «Перевірити» делает `GET /api/health` с введёнными URL/ключом, не сохраняя их; показывает «Backend вимагає API key», «Неправильний API key» или ошибку сети.
- Ключ по-прежнему только в заголовке `X-API-Key` и в `sessionStorage`; в URL, логах, сообщениях об ошибках и отчётах его нет.

## 2. Тесты

- `server/tests/test_api_auth.py` — 6 тестов: auth disabled по умолчанию, 401 без/с неверным ключом, 200 с верным, health без секретов, ticket требует ключ и одноразовый, просроченный ticket отклоняется, WS без ticket отклоняется / с ticket принимает `live_data`.
- `web/tests/auth.test.js` — 5 тестов: ключ только в заголовке, WS ticket как subprotocol (не в URL), 401 → `error.status` без секрета, отсутствие ticket → `unauthorized` без socket, очистка ключа убирает заголовок.
- Результаты: **backend 492/492 OK** (было 486; +6), **web 49/49 PASS** (было 44; +5).

## 3. Что нужно для включения на production (не выполнялось)

1. Добавить `SUNLINK_API_KEY=<случайная строка ≥32 байт>` в `.env` сервиса `sunlink-https.service` (вне репозитория).
2. Развернуть `server/api_auth.py` + `deye_gateway.py` в `/opt/sunlink/backend-stage25b1`, перезапустить сервис.
3. Ввести тот же ключ в Web UI (Налаштування → API ключ → Зберегти). Ключ хранится в `sessionStorage` вкладки.
4. Android-клиент сейчас не отправляет `X-API-Key`; после включения auth на production он потеряет доступ до отдельного обновления. Поэтому включение auth — решение владельца, не часть этого этапа.

## 4. Ограничения и известные пробелы

- CORS остаётся `allow_origins=["*"]` с `allow_credentials=True` — это небезопасная комбинация, но её изменение затрагивает production-конфигурацию и выходит за рамки этапа; зафиксировано как отдельный риск.
- Ticket store in-memory: при рестарте процесса выданные tickets теряются (клиент просто запросит новый). Для одного процесса это приемлемо; для нескольких воркеров нужен общий store.
- Нет rate-limit на `ws-ticket` и REST: не добавлялся, чтобы не вводить новые зависимости и не менять поведение production.
- Браузерная приёмка по-прежнему не выполнена (Firefox headless падает по GL, automation-инструмента нет); auth-flow проверен на уровне Node-тестов и `TestClient`.

## 5. Границы

Production, `.env`, systemd, TLS/DNS, SQLite, feature flags, Modbus, инвертор, Ebyte, MikroTik не менялись. FC06/FC16 и реальные Modbus-запросы не выполнялись. Android, APK, GitHub Release не затронуты. Web не разворачивался. `мобильное приложение.txt` сохранён. `__pycache__/deye_gateway.cpython-313.pyc` (tracked артефакт от прошлых запусков) не коммитится.

Commit Stage 83 создаётся после отчёта; hash сообщается в финальном ответе.
