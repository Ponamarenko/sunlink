# SunLink Web

Первый рабочий вертикальный срез веб-клиента SunLink: read-only dashboard для desktop и mobile на базе уже существующего backend.

## Стек и обоснование

- **Vanilla ES modules + CSS + Node built-in `node:test`**, без npm-зависимостей.
- В репозитории нет JS-тулчейна (`package.json` отсутствовал), а production — это Python/FastAPI + Android/Gradle. Добавление React/Vite создало бы новый lockfile и dependency tree радипервый  экрана; ванильный подход оставляет репозиторий воспроизводимым и собираемым без сети.
- Модули изолированы: `api` (REST/WS), `telemetry` (merge и состояния), `format`, `history` (gap-aware series), `dashboard` (UI), `main` (bootstrap). Тесты запускаются в Node без браузера.

## Локальный запуск

```bash
cd sunlink-svitgrid/web
npm start
# открыть http://127.0.0.1:4173/
```

`npm start` поднимает `python3 -m http.server` из каталога `web`. ES-модули требуют HTTP, а не `file://`.

Backend по умолчанию: `https://sunlink.pp.ua:9443`. Его можно изменить в UI («Налаштування») — значение сохраняется в `localStorage`. WebSocket URL выводится автоматически: `https://…:9443` → `wss://…:9443/ws`.

API-ключ: текущий backend **не требует авторизации** (read-only CORS `*`). Клиент поддерживает необязательный `X-API-Key` для будущего backend и хранит его только в `sessionStorage`. Секреты не коммитятся.

## Сборка

```bash
cd sunlink-svitgrid/web
npm run build
# результат: web/dist ( индекс, CSS, ES-модули )
npm test
```

Сборка копирует статику в `dist/`, не компилирует код. `dist/` не добавляется в Git.

## Используемые API

- `GET /api/telemetry/full` — initial snapshot.
- `GET /api/telemetry/quality` — диагностика и свежесть.
- `GET /api/history/series?parameter=pv_total_power&period=24h|7d|30d` — реальная история с `gap`-точками.
- `WS /ws` — `live_data` кадры; merge в full-модель без потери полей.

Нет второго poller'а, Modbus-клиента илиREST-опроса на каждый UI-компонент: один websocket на страницу и один initial REST load.

## Ограничения данных

- `null` отображается как «—» и никогда не подменяется нулём.
- `carried_over` означает «Оновлюється»; старое значение остаётся видимым со статусом «Дані застаріли».
- Grid voltage из регистра 150 остаётся неподтверждённым и не показывается в web как достоверное.
- Load power, grid power/frequency/current, battery current/power/temperature остаются недоступными, пока конфликты не разрешены в backend.
- История рисуется только по подтверждённым точкам; пропуски (`gap=true` / `value=null`) разрывают линию. Если endpoint unavailable — показывается «Історія недоступна», а не синтетический график.
- Web-клиент не меняет Android и production; deployment веб-клиента не выполнялся.
