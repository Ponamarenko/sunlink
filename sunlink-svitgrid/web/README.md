# SunLink Web

Read-only dashboard для desktop і mobile на базі існуючого SunLink backend. Stage 79: підтверджені напрямки потоків, reduced-motion, правдиві підписи історії та CSV експорт.

## Стек

Vanilla ES modules + CSS + Node `node:test`, без runtime-залежностей.Backend — Python/FastAPI, Android — Gradle; новий JS-тулчейн не додавався.

## Запуск

```bash
cd sunlink-svitgrid/web
npm start     # http://127.0.0.1:4173/
npm test      # node --test
npm run build # dist/
```

`npm start` використовує `python3 -m http.server`. ES-модулі не працюють через `file://`.

Backend за замовчуванням: `https://sunlink.pp.ua:9443`; змінюється в UI і зберігається в `localStorage`. Допускається тільки `http(s)://host[:port]` без path/query/hash/credentials; `HTTP→ws`, `HTTPS→wss`. Поточний backend авторизації не вимагає; опційний `X-API-Key` зберігається лише в `sessionStorage` (живе до закриття вкладки) і ніколи не додається в URL. Кнопка «Очистити ключ» видаляє його з `sessionStorage` і з майбутніх REST-запитів.

## Напрямки потоків

| Потік | Поле | Знак/напрямок | Статус |
|---|---|---|---|
| PV → інвертор | `pv.total_power` (186–188, PHYSICALLY_VERIFIED, W) | `> 1 W` = генерація в інвертор | **підтверджено** |
| Мережа | `grid.power` (169, S_WORD ×10, конфлікт масштабу) | невідомий | нейтральна лінія без стрілки |
| Навантаження | `load.power` (175/178 конфлікт семантики) | невідомий | нейтральна лінія без стрілки |
| Батарея | `battery.power` (190, масштаб/знак не підтверджені) | невідомий | нейтральна лінія без стрілки |

Стрілка й анімація з'являються **тільки** для підтвердженого PV-потоку з валідним, актуальним значенням (`> 1 W`, не `null`, не stale, не `carried_over`). Для `null`/`0`/stale/`carried_over`/невідомого напрямку показується текстова мітка «Напрямок не підтверджено» або «Немає даних» — нейтральна лінія без стрілки. Анімація не є єдиним каналом інформації; `@media (prefers-reduced-motion: reduce)` її вимикає.

## Історія та CSV

Реально доступні ряди (`/api/history/series`): `pv_total_power` (W), `battery_soc` (`%`), `daily_grid_import`, `daily_grid_export`, `daily_battery_charge`, `daily_battery_discharge` (kWh). `load_power` повертає 0 точок і не відображається.

Графік показує інтервал і пропуски з API, підписи часу початку/кінця ряду та окремі стани для порожнього ряду й помилки endpoint. Пропуски (`gap=true`/`value=null`) розривають лінію; клієнт не інтерполює й не агрегує інтервали.

Кнопка «Експорт CSV» експортує вже завантажений ряд: `timestamp,parameter,period,value,gap,samples`. Пропуски мають timestamp і порожнє `value` з `gap=true`; фіктивні точки не додаються. Додаткового опитування backend CSV не виконує.

## Стани даних

`null` → «—»; реальний `0` не підміняється; `carried_over` → «Оновлюється»; stale/offline → «Дані застаріли» / «Немає з'єднання» зі збереженням останнього числа. Пізні WS-кадри з меншим `sequence` не перезаписують новіший стан.

## Доступність

Skip-link, ARIA-ролі для вкладок/графа, `aria-pressed`, `aria-label`, видимий focus, горизонтальний скрол вкладок на мобільних, таблиці в `.table-scroll`.

## Безпека та acceptance

- Усі рядки backend/DTO/історії/помилок/настроек екрануються перед вставкою в DOM (`escapeHtml`).
- Вихідні залежності відсутні: немає зовнішніх шрифтів, зображень, скриптів, аналітики; єдиний адресат — налаштований backend.
- Збірка копіює тільки `index.html`, `styles.css` і `src/`; тести/fixtures/секрети в `dist/` не потрапляють.
- Автоматичні перевірки: XSS-рядки, валідація URL, API key в header/помилках, Clear key, статична збірка, arrow-key навігація вкладок.
- Локальний HTTP smoke: `GET /` → 200, `GET /src/main.js` → 200.
- Браузерні сценарії з реальним рендерингом (initial load, offline/backend error, WS reconnect, mobile layout, CSV download) у цьому середовищі не автоматизовані — див. Stage 80 report.

## Обмеження

Grid voltage (150) не підтверджений. Load/Grid power, battery power/current/temperature заблоковані конфліктами. Web не розгортався на production; APK/Release не публікувалися.
