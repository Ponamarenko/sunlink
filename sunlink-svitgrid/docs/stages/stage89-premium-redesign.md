# Stage 89 — SunLink Web UI Premium Redesign

База: Stage 88 = **`58036a9`** (`Fix Web UI fetch context error`). Stage 89 commit — создаётся этим этапом (SHA в финале). Production не менялся: backend, `.env`, Modbus, polling, Android, сервис не тронуты, auth не включался.

## 1. Что было выучено перед изменениями

- `dashboard.js`: один `render()` делал `root.innerHTML = ...` **на каждое состояние**, включая WS-кадр — полное пересоздание DOM (мигание карточек, потеря фокуса, ненужная работа).
- `telemetry.js`: `FLOW_EVIDENCE` явно помечает Grid/Load/Battery направления **неподтверждёнными** (конфликт знаков reg 169/175/190); активен только PV → інвертор. Это ограничение сохранено — активные стрелки не рисуются там, где знак не верифицирован.
- Реальные поля: `pv.*` (V/A/W, 3 строки, daily/total), `battery.*` (SOC/voltage/current/power/temp/energy), `grid.*`, `load.*`, `inverter.*`, `energy.*`, `quality`, `status/warnings/errors/system`. Отсутствующие значения — `null`/`unavailable`, Convert в «—»/«Недоступно», не в ноль.
- REST/WS контракты не менялись; API-клиент Stage 88 (`fetch.bind(globalThis)`) сохранён.

## 2. Визуальные изменения

**Палитра по ТЗ:** фон `#070B14`, поверхности `#0F1726`, границы `#24324D`, текст `#F8FAFC`, вторичный `#94A3B8`, Solar `#F5B942`, Battery `#10B981`, Grid `#3B82F6`, Load `#F59E0B`. Добавлены два мягких radial-градиента,верхние до 1320 px,Inter/system-шрифт, tabular numerals.

**Главный экран (Огляд):**
- верхняя панель: логотип SUNLINK WEB, источник, SEQ, бейдж статуса, время обновления, «Налаштування»;
- hero-блок: крупная текущая PV-мощность (clamp 46–84 px), SOC-кольцо (`conic-gradient`, заполняется из реального SOC), подпись «Оновлено <time>», честные чипы потоков;
- блок Energy Flow: SVG-схема PV → Інвертор → Батарея/Дім/Мережа с цветными node-рамками и активной анимацией только у подтверждённого PV-потока;
- 5 карточек (Solar, Battery SOC, Grid, Load, Daily Energy) с крупным значением, единицей, названием и бейджем достоверности;
- 6 быстрых метрик (PV1/PV2/PV3, імпорт/експорт за добу, заряд батареї) с цветными полосками;
- история: сетка графика, подписи осей (время/мин/макс), переключатели 24h/7d/30d и 6 параметров, экспорт CSV;
- «Якість даних».

**Навигация:** 9 разделов вместо 6 — Огляд, Energy Flow, Solar, Battery, Grid, Load, Analytics, Diagnostics, All Parameters. Новые разделы построены **только на существующем snapshot**: Analytics — таблица всех числовых показателей с их реальными `unit` и статусом; Diagnostics — WS-состояние, sequence, stale, last success, циклы/ошибки; All Parameters — полная таблица категорий с quality/origin/carry-over/timestamp. Дублирующих экранов нет.

**Поведение:** `setState()` различает структурные изменения (tab/history/period/series/error/transport/quality/baseUrl) и live-обновления. WS-кадр вызывает только `updateLive()` — точечную замену `textContent` у `[data-live]` и `--soc` у кольца. Полный `innerHTML` не трогается. Переходы/анимации мягкие, есть `prefers-reduced-motion`, фокус-контуры, skip-link, адаптив `@media (max-width: 900px)` и `(max-width: 720px)`.

## 3. Изменённые файлы

- `web/src/dashboard.js` — переработан полностью: компоненты (`metricCard`, `quickMetric`, `historyPanel`, `flowDiagram`, `analytics`, `diagnostics`, `allParameters`), 9 вкладок, `setState`/`updateLive`, SOC-ring, оси графика.
- `web/styles.css` — полностью новая премиальная тема и адаптивная сетка.
- `web/tests/acceptance.test.js` — +3 теста Stage 89 (разделы/честные подписи, отсутствие DOM-rebuild на WS, палитра + проверка что `fetch.bind` Stage 88 не потерян).
- `docs/stages/stage89-premium-redesign.md` — отчёт.

## 4. Тесты и сборка

| Набор | Результат |
|---|---|
| `npm test` | **58/58** (было 55) |
| `node --check` всех `src/*.js`, `tests/*.test.js`, `scripts/*.js` | OK |
| `npm run build` | `web/dist` — 9 файлов |
| dist: тесты/fixtures/секреты/localhost | отсутствуют |

## 5. Реальная браузерная приёмка

Playwright Chromium 131 (headless), установлен в `/tmp/opencode/pw` (в репозиторий не входит). Backend — локальный demo-режим (`http://127.0.0.1:18800/app/`, без Modbus).

- Desktop 1440×980 и mobile 390×844: 9 вкладок открываются, заголовки корректны.
- **Нет DOM-rebuild на WS:** счётчик `innerHTML`-присваиваний `#app` за 34 с с десятками WS-кадров `0 → 0`; клик по вкладке дал ровно `+1` (structural render). SEQ живой (947 → 972). Ошибок страницы 0.
- «Перевірити» (Stage 88 регрессия): ошибки `does not implement interface Window` нет, `GET /api/health` уходит на backend.
- Единицы в Analytics исправлены по полевым метаданным: `211,0 W`, `85,0 %`, `53,2 V` (была ошибочная группировка `W` у всех).
- Отсутствующие значения показываются «—» / «Недоступно» (Grid/Load/Daily в demo), нулями не подменяются. Направления Grid/Load/Battery помечены «напрямок не підтверджено».

**Фактические скриншоты** (браузерный рендер, не макеты):
- `/tmp/opencode/stage89-desktop-overview.png`
- `/tmp/opencode/stage89-mobile-overview.png`
- `/tmp/opencode/stage89-desktop-flow.png`, `-solar.png`, `-battery.png`, `-grid.png`, `-load.png`, `-analytics-final.png`, `-diagnostics.png`, `-parameters.png`, `-settings.png`
- мобильные: `/tmp/opencode/stage89-mobile-flow.png`, `-analytics.png`, `-diagnostics.png`, `-parameters.png`, `-settings.png`

Скриншоты сделаны в **demo-режиме** (`demo_simulator` явно написано в интерфейсе) — это не реальные показания инвертора; дизайн и поведение проверены на реальной структуре телеметрии, а auth/Modbus-данные не подменялись.

## 6. Честность и ограничения

- Второй источник телеметрии не создан, WS-обновление не сломано, REST/WS контракты неизменны.
- Запрещённые изменения не выполнялись: Android, Modbus, polling, backend, `.env`, auth, production — без изменений.
- Регрессия Stage 88 проверена тестом и браузером.

## 7. Что осталось до production deployment

1. Скопировать свежий `web/dist` (9 файлов, уже собран) в `/opt/sunlink/backend-stage25b1/web/dist/` — backend Stage 87 уже раздаёт этот каталог по `/app/`, код backend менять не нужно.
2. Backup, `curl -k https://127.0.0.1:9443/app/` (200 + ассеты), публичный `https://sunlink.pp.ua:9443/app/`.
3. Отдельное разрешение на перезапуск `sunlink-https.service` (перезапуск не требуется для статики, но нужен если менялся backend — в Stage 89 он не менялся).
4. Проверить в реальном браузере с `deye_modbus` вместо demo (SOC/PV/энергия), мобильную ширину.

**Rollback:** для репозитория — `git revert`; на production (если bundle уже скопирован) — восстановить `web/dist` из backup Stage 87.
