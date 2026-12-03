# Stage 84 — Unified Android + Web API Authentication

База: `844f91f53f801b1c3f4e1da7612bf550bd6e45ff` (Stage 83).
Реализация единого механизма авторизации для Android и Web + исправление CORS. **Production, `.env`, systemd, TLS/DNS, feature flags, Modbus, инвертор, сеть не менялись.** Backend не разворачивался; авторизация на production не включалась; APK и Web не публиковались.

## 1. Backend — CORS allowlist

`server/api_auth.py`: `parse_cors_origins(raw)` — явный список из `SUNLINK_CORS_ORIGINS` (через запятую). Правила: пусто/не задано → `[]` (нет cross-origin доступа); `*` отбрасывается всегда; принимаются только `http(s)://host[:port]` без path/query/fragment/credentials/пробелов; дубликаты схлопываются. `cors_config()` отдаёт в `/api/health` только `cors_origins_count` и имя переменной — сами origins не раскрываются.

`server/deye_gateway.py`: `CORSMiddleware(allow_origins=parse_cors_origins(os.getenv("SUNLINK_CORS_ORIGINS")), allow_credentials=True, allow_methods=["GET","POST","OPTIONS"], allow_headers=["X-API-Key","Content-Type","Authorization"])`. Комбинация `*` + credentials устранена. Домен Web UI не зашит — задаётся конфигом. Android (OkHttp) не браузер и CORS не затрагивает.

Тесты `tests/test_api_auth.py::TestCorsAllowlist` (4): парсер (wildcard/мусор/дубликаты/credentials), preflight разрешённого origin → echo + `allow-credentials: true` + `X-API-Key` в allow-headers, неизвестный origin → не эхо и не `*`, пустой конфиг → нет `allow-origin`, health без origins.

## 2. Android — API key

Новая зависимость: `androidx.security:security-crypto:1.1.0` (стабильный; официальный Keystore+Tink механизм — без него пришлось бы писать крипто вручную). Тянет `tink-android 1.8.0`, `collection 1.4.2`.

| Файл | Что делает |
|---|---|
| `data/ApiKeyStore.kt` (новый) | `EncryptedSharedPreferences` (`sunlink_secure_prefs`, MasterKey AES256-GCM в Android Keystore, значения AES256-GCM). `apiKey` читает диск один раз, дальше память; `setApiKey()` через `commit()`; blank → очистка; при недоступном Keystore — in-memory на процесс, не plaintext на диск. `redact()` для логов. Логирование через `AppLog` (без `android.util.Log` напрямую). |
| `data/AppLog.kt` (новый) | Фасад логирования: `android.util.Log` в JVM unit-тестах — native stub и ронял error-корутины до обновления UI. Поведение на устройстве не меняется. |
| `network/ApiKeyInterceptor.kt` (новый) | OkHttp interceptor: `X-API-Key` на все запросы, кроме `/`, `/api/health`, `/api/version`; ключ берётся из провайдера на каждый вызов (смена/очистка действует со следующего запроса без пересоздания клиента); счётчик 401/403 (`consumeAuthFailure`/`resetAuthFailures`). |
| `network/RetrofitClient.kt` | `installApiKeyStore(store)`, `authInterceptor()`, `redactHeader("X-API-Key")` в `HttpLoggingInterceptor` (ключ не попадает в логи даже в debug). |
| `network/TelemetryWebSocketClient.kt` | `apiKeyProvider` → `X-API-Key` на WS-handshake (OkHttp умеет заголовки — ticket не нужен); `401/403` на handshake → `WsTransportState.UNAUTHORIZED` без бесконечного reconnect. |
| `viewmodel/MainViewModel.kt` | `authRequired: StateFlow`, `authRequiredMessage` («Потрібен API key: перевірте ключ у Налаштуваннях»), `onApiKeyChanged()` (сброс флага + reconnect WS), `apiKeyStore`. `applyError` подменяет техническую ошибку на понятную при 401/403, `lastGood` сохраняется (данные stale, не нули). `applySuccess` сбрасывает флаг. Все `Log.*` → `AppLog.*`. |
| `MainActivity.kt`, `ui/SvitGridApp.kt` | `installApiKeyStore` в `onCreate` до первой композиции (ViewModel не успеет сделать запрос без заголовка); идемпотентный повтор в `LaunchedEffect`. |
| `ui/SvitGridApp.kt` `SettingsScreen` | В существующем экране — карточка «API key»: статус (сохранён/не задан), поле пароля (никогда не показывает сохранённый ключ), «Зберегти»/«Очистити», подсказка при `authRequired`; строка «Стан з'єднання» → «Потрібен API key». Нового экрана нет. |

**Совместимость без auth:** если `SUNLINK_API_KEY` на сервере не задан, сервер не проверяет заголовок; Android без ключа шлёт запросы без `X-API-Key` — поведение прежнее. Modbus, polling, интервал опроса, логика телеметрии не тронуты.

## 3. Web — совместимость (проверено, не переписывалось)

Stage 83 механизм работает с новым backend без изменений: REST `X-API-Key` (в `allow_headers`), `POST /api/auth/ws-ticket` → subprotocol, состояния `unauthorized`/`reconnecting`/`open`/`unavailable`, смена/очистка ключа, ключ не в URL. Добавлен 1 контракт-тест на новый health (`auth_enabled`, `cors_*`) и на то, что клиент не шлёт `Origin` и не кладёт ключ в URL. `web/README.md` обновлён (auth + CORS). `web/dist` собран чисто (9 файлов, без тестов/fixtures/секретов).

## 4. Тесты и сборка

| Набор | Результат |
|---|---|
| Backend `python3 -m unittest discover` | **496/496 OK** (было 492; +4 CORS) |
| Android `:app:testDebugUnitTest` | **338/338 PASS** (было 320; +18: `ApiKeyInterceptorTest` 6, `ApiKeyStoreTest` 7, `MainViewModelAuthTest` 5) |
| Web `npm test` | **50/50 PASS** (было 49; +1) |
| `./gradlew :app:assembleDebug` | BUILD SUCCESSFUL |
| `npm run build` | `web/dist/` — 9 production-файлов |

**APK (debug, для ручной установки, не коммитится, не публикуется):**
- Путь: `sunlink-svitgrid/app/build/outputs/apk/debug/app-debug.apk` (копия: `/tmp/opencode/stage84/sunlink-stage84-debug.apk`)
- SHA-256: `f95df4047d812c90988426ff7c50e73cfd608925a0bdecee9395b969b73ade05`
- Размер 22 839 771 байт; versionCode 83; versionName 2.58.0; minSdk 26.

**Web dist:** `sunlink-svitgrid/web/dist/` (index.html, styles.css, src/*.js). Не разворачивался.

## 5. Что осталось для единого production-запуска

1. **Backend deploy** (не выполнялся): `server/api_auth.py` + `deye_gateway.py` → `/opt/sunlink/backend-stage25b1`, restart `sunlink-https.service`.
2. **`.env`** (вне репозитория, владельцем): `SUNLINK_API_KEY=<≥32 случайных байт>`; `SUNLINK_CORS_ORIGINS=https://<домен Web UI>` (без `*`). Пока переменных нет — auth выключен, CORS пуст, всё работает как раньше.
3. **Android**: установить Stage 84 APK, Налаштування → API key → Зберегти. Старые APK (≤2.58.0 stage70) после включения auth на сервере потеряют доступ.
4. **Web**: ввести тот же ключ в UI; origin Web UI должен быть в `SUNLINK_CORS_ORIGINS`.
5. **Порядок**: сначала deploy backend с пустым ключом (безопасно), затем задать ключ и раздать клиентам.

## 6. Границы

Production, `.env`, systemd, TLS/DNS/firewall, SQLite, feature flags, Modbus, инвертор, Ebyte, MikroTik не менялись. FC06/FC16 и реальные Modbus-запросы не выполнялись; второй poller не создавался. Авторизация на production не включалась. APK/GitHub Release/Web не публиковались. `мобильное приложение.txt` сохранён; APK не в git.

Commit Stage 84 создаётся после отчёта; hash сообщается в финальном ответе.
