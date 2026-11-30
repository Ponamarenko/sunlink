# Stage 69 — Final APK Build & GitHub Release

Дата: 2026-11-30. Commit сборки: `d02154325ea0338c3a86267c32343a8246e09dc8` (Stage 68).
Production backend, `.env`, feature flags, Modbus polling, инвертор, Ebyte и сеть не изменялись.

## 1. Подготовка

- `HEAD` и `origin/main` совпадали с Stage 68; посторонних незакоммиченных изменений не было (кроме пользовательского `мобильное приложение.txt`, он сохранён).
- `applicationId = com.sunlink.svitgrid`, `namespace = com.sunlink.svitgrid`, `minSdk = 26`, `targetSdk = 34`.
- `versionName = "2.58.0"`, `versionCode = 83`.
- В `app/build.gradle.kts` **нет** `signingConfigs` для release:Production-signing конфигурация отсутствует. Самодельный keystore не создавался, чужие ключи не использовались. Собран **debug APK** и явно опубликован как **TEST / PRERELEASE**.

## 2. Сборка и проверки

Команда: `ANDROID_HOME=/root/Android ./gradlew testDebugUnitTest assembleDebug --offline --no-daemon` — **BUILD SUCCESSFUL**.

- Android unit tests: **310/310 PASS**, 0 failures, 0 errors, 0 skipped (совпадает с Stage 68; тесты и Paparazzi-эталоны не переписывались).
- APK: `app/build/outputs/apk/debug/app-debug.apk`, скопирован во временный файл для загрузки (в репозиторий не добавлялся).
- `aapt2 dump badging`: `package: name='com.sunlink.svitgrid' versionCode='83' versionName='2.58.0'`, `minSdkVersion='26'`, `targetSdkVersion='34'`, label `SunLink`.
- `apksigner verify --print-certs`: подпись **Android Debug**, `C=US, O=Android, CN=Android Debug`, SHA-256 сертификата `97ab49215716966b3e46712aad9fbc740fb795d346ea84d21157f6c94928e2bb`. Это не production-подпись.
- Размер: **22 019 569 байт** (~21 МБ).
- SHA-256 APK: `abfd71391fb7505cea8d85c0945839260ef527c65c5bf45b4e1da9b7c1bf3522`.

## 3. GitHub Release

Создан prerelease с уникальным тегом `android-v2.58.0-stage69-final-prerelease` (существующий Stage 58 tag не переиспользовался):

- Release: https://github.com/Ponamarenko/sunlink/releases/tag/android-v2.58.0-stage69-final-prerelease
- Asset: https://github.com/Ponamarenko/sunlink/releases/download/android-v2.58.0-stage69-final-prerelease/sunlink-stage69-debug.apk
- `isPrerelease = true`, asset name `sunlink-stage69-debug.apk`.

Публикация подтверждена GitHub API. Asset скачан обратно: размер 22 019 569 байт и SHA-256 `abfd71391fb7505cea8d85c0945839260ef527c65c5bf45b4e1da9b7c1bf3522` — совпадают с локальной сборкой.

## 4. Что внутри

APK собран из состояния Stage 68 с реальной production-телеmetrieй Stage 67:

- Home/Battery: SOC, daily charge/discharge;
- PV: PV1–3 voltage/current/power, total PV power, daily/total PV energy;
- Grid: import/export energy; `grid.voltage_l1` помечен «Перевіряється» до подтверждения масштаба;
- Energy Flow/Energy: реальные PV/battery/grid значения, без выдуманных потоков.

Недоступные и конфликтные параметры остаются «Недоступно»/«—»; 52 R/W элемента, TOU, BMS и battery modules не активированы.

## 5. Установка

1. Скачать APK по прямой ссылке выше на Android-устройство (Android 8 / API 26+).
2. Разрешить установку из неизвестных источников для браузера/файлового менеджера.
3. Открыть APK и установить. При запросе на обновление текущей версии подпись debug отличается от production — при необходимости удалить предыдущую debug-сборку.
4. В приложении убедиться, что SoC и PV/Energy показывают реальные значения.

ADB/USB-проверка в этой среде не выполнялась: пользователь установит APK самостоятельно.

## 6. Ограничения и итог

- APK debug-signed, поэтому это **не production release**; заголовок и описание Release явно помечают prerelease.
- `versionName`/`versionCode` не менялись: сборка выполнена из последнего проверенного состояния без модификации исходников.
- Никаких изменений backend, Modbus, `.env`, feature flags, сети и инвертора не было; FC06/FC16 не выполнялись.
- APK/AAB/build outputs в `main` не коммитились.

Проект завершён на успешной публикации APK. Stage 70 и новые исследовательские этапы не создавались.
