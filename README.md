# rag-doc-chat — База знаний с AI-ассистентом (VitePress + RAG)

Веб-приложение базы знаний с кастомной темой на **VitePress**, автоматической синхронизацией статей из Git (**Docs-as-Code**) и встроенным **RAG-ассистентом**, отвечающим строго по содержимому базы со ссылками на страницы-источники.

---

## Как устроена архитектура

Проект работает на связке **`npm` (VitePress)** + **`uv` (Python / FastAPI / Qdrant)** + **скрипты запуска и поллинга (`scripts/`)**:

1. **Сайт базы знаний (`docs/` + VitePress):**
   - Все статьи лежат в `docs/` в формате Markdown. Путь к файлу напрямую формирует URL статьи: `docs/section/page.md` → `/section/page`.
   - Для локальной разработки темы и стилей используется `npm run docs:dev` (`http://localhost:5173`).
   - На стенде `npm run docs:build` собирает статику, а VitePress Preview раздаёт её на `http://localhost:8080`. После публикации стенд перезапускает preview, чтобы обновить список страниц и ресурсов.

2. **Автообновление при пуше в Git ([scripts/git_sync.sh](./scripts/git_sync.sh))**
   - Стенд проверяет `origin/main` через `git fetch` каждые 10 секунд. Для демонстрации можно задать `POLL_INTERVAL=2`. К интервалу опроса добавляется время сборки и индексации.
   - При появлении нового коммита в ветке `main` скрипт автоматически:
     1. загружает обновления (`git pull --ff-only origin main`);
     2. собирает сайт во временный каталог и заменяет `docs/.vitepress/dist` только после успешной сборки;
     3. вызывает `POST /api/reindex`, чтобы чат учитывал добавление, правку и удаление статей. При недоступности API скрипт повторяет запрос в следующем цикле.

3. **Бэкенд и локальное векторное хранилище на `uv` (`:8000`):**
   - Python-зависимости и запуск сервисов управляются через **`uv`**.
   - **Стартовый сервер (`mock-backend/`):** на раннем этапе разработки на порту `8000` запускается лёгкий HTTP-сервис с целевым контрактом (`POST /api/chat`, `POST /api/reindex`, `GET /api/stats`). При `/api/reindex` он читает `.md`-файлы из `docs/` и возвращает тестовые ответы с реальными ссылками на статьи. Это позволяет параллельно вести разработку фронтенда и тестировать синхронизацию с Git с первого дня.
   - **Основной RAG-бэкенд (`backend/`)** запускается на порту `8000`. FastAPI разбивает Markdown по разделам, локальная модель `intfloat/multilingual-e5-small` вычисляет векторы, а Qdrant хранит их в `backend/qdrant_data/`. При старте и по `POST /api/reindex` сервис сравнивает SHA-256 файлов, пересчитывает изменённые статьи и исключает удалённые.
   - Для ответа сервис выбирает до пяти релевантных фрагментов и передаёт их вместе с вопросом и последними шестью репликами выбранному серверу через **OpenAI-compatible Chat Completions API**. Модель возвращает JSON с ответом и номерами использованных фрагментов, по которым сервер формирует ссылки на разделы VitePress. Если поиск не нашёл подходящих фрагментов, сервис возвращает `has_context: false` без обращения к LLM.
   - Провайдер задаётся только на сервере в `backend/.env` переменными `OPENAI_API_KEY`, `OPENAI_BASE_URL` и `OPENAI_MODEL` (по умолчанию используется стандартный OpenAI с `OPENAI_MODEL=gpt-6-luna`; поддерживаются OpenRouter и другие совместимые серверы, включая опциональное подключение локальной модели через совместимый сервер). При переходе со старого `.env` замените `gpt-6.2-sol` на модель, поддерживающую Chat Completions; при смене `OPENAI_BASE_URL` обновите также ключ и имя модели и перезапустите бэкенд. Без ключа доступны индексация, статистика и поиск, а запросы, требующие генерации, возвращают HTTP 503. Учитывайте, что выбранный сервер LLM получает вопрос, последние реплики истории и найденные фрагменты статей.
   - [scripts/start_stand.sh](./scripts/start_stand.sh) запускает VitePress Preview, API и синхронизацию с Git одной командой. [Инструкция для стенда](./QUICKSTART.md#stand)

---

## Структура репозитория

```text
rag-chat/
├── docs/                          # Корень сайта VitePress (контент + тема)
│   ├── .vitepress/                # [Служебная] конфиг сайта, кастомная тема и Vue-виджет чата
│   │   └── theme/
│   │       └── components/
│   ├── public/                    # [Служебная] изображения, иконки и статика
│   ├── index.md                   # [Служебная] главная страница (лендинг базы знаний)
│   ├── study/                     # Учёба, аттестация и перевод
│   ├── finance/                   # Стипендии, материальная помощь и оплата обучения
│   ├── campus/                    # Общежитие, документы, корпуса и поликлиники
│   ├── services/                  # Цифровые сервисы, справки и библиотека
│   └── life/                      # Студенческие организации, спорт и карьера
├── mock-backend/                  # Стартовый HTTP-сервер (:8000) на uv для ранней интеграции
├── backend/                       # Основной RAG-бэкенд (uv + FastAPI + эмбеддинги + Qdrant)
├── scripts/                       # Скрипты запуска стенда, Git-поллинга, валидации и QA
├── plan/                          # Индивидуальные планы работ по ролям (3 контрибьютора)
├── API_CONTRACT.md                # Утверждённый REST API-контракт (:8000) с примерами curl
├── QUICKSTART.md                  # Запуск VitePress и RAG или mock API
└── PLAN.md                        # Сводный 7-дневный план и сценарий демо
```

### Где лежат статьи базы знаний (`docs/`)

Внутри папки `docs/` **служебными** являются только:
- `docs/.vitepress/` — настройки навигации, стили и код виджета;
- `docs/public/` — картинки и иконки;
- `docs/index.md` — главная страница сайта.

**Все остальные подпапки и `.md`-файлы внутри `docs/` — это контент базы знаний.** Любой новый `.md`-файл, добавленный в `docs/` или в его подпапку, после сборки (`npm run docs:build`) автоматически становится страницей на сайте с URL по пути файла:
- `docs/study/brs.md` → `/study/brs`
- `docs/finance/scholarships.md` → `/finance/scholarships`

Для новой статьи используйте путь `docs/<section>/<slug>.md`. Пишите имена папок и файлов строчными латинскими буквами, разделяя слова дефисами. В YAML укажите `title`, `description`, `category`, `tags` и дату `updated`. Повторите заголовок в единственном H1, разделите материал на смысловые разделы H2 и H3, в конце приведите источники. Проверяйте даты и условия по документам УрФУ. Если правило относится к конкретному году или программе, укажите это рядом с ним.

Добавьте ссылку в нужную группу `sidebar` в [конфигурации VitePress](./docs/.vitepress/config.mts). Функция `existing` показывает только пункты, для которых уже есть файл. При сборке главная страница получает тот же список через `DomainGrid`. Индексатор читает статьи независимо от меню и исключает `docs/index.md`, `docs/.vitepress/` и `docs/public/`.

---

## Быстрый старт, план работ и API-контракт

- Запуск сайта и API локально после `git clone`: **[QUICKSTART.md](./QUICKSTART.md)**.
- Утверждённый REST API-контракт (`POST /api/chat`, `POST /api/reindex`, `GET /api/stats`), правила CORS и якорей: **[API_CONTRACT.md](./API_CONTRACT.md)**.
- Календарный план по дням, распределение ролей и сценарий демонстрации: **[PLAN.md](./PLAN.md)**.

---

## Источники статей об УрФУ

В справочнике использованы открытые материалы УрФУ и федеральные нормативные акты. В конце каждой статьи перечислены её источники. Для сроков, тарифов и условий приёма сверяйте учебный год и редакцию документа.

> При проверке 27 декабря 2026 года основной сайт `urfu.ru` вернул HTTP 403 для 16 ссылок из исходных статей. Содержимое этих страниц и документов повторно проверить не удалось.

### Учёба и аттестация

| Тема | Источники |
| --- | --- |
| Балльно-рейтинговая система | [Положение о БРС](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/brs/SMK-PVD-8.2.4-01-222-2020_Polozhenie_o_Polozhenie_o_ballno_rei__tingovoi___si..._compressed.pdf), [Регламент по БРС](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/brs/Prikaz_po_osnovnoi___dejatelnosti_No_0794_03_ot_30.09.2020__Reglament_po_BR....pdf) |
| Онлайн-курсы и прокторинг | [Регламент УрФУ от 05.09.2022](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/2021/Reglament_realizacii_uchebnykh_disciplin_s_primeneniem_onlai__n-kursov_v_UrF....pdf), [Портал онлайн-обучения](https://inf-online.urfu.ru/ru/) |
| Практика | [Порядок прохождения и бланки](https://urfu.ru/ru/students/documents/praktika/), [Приказ № 685/03 на 2026/27 учебный год](https://urfu.ru/fileadmin/user_upload/urfu.ru/sveden/education/Prikaz_po_osnovnoi_dejatelnosti__O_provedenii_uchebnoi__proizvodstvennoi_i_preddiplomnoi_prakti_No_685_ot_10.08.2026.pdf) |
| Международный обмен и выбор физкультуры | [Навигатор первокурсника, раздел «Учёба»](https://privet.urfu.ru/education) |
| Военный учебный центр | [Обзор для студентов](https://privet.urfu.ru/military), [Условия приёма на программу подготовки солдат в 2026 году](https://vuc.urfu.ru/ru/abiturientam-i-studentam/uslovija-priema/podgotovka-soldat/) |
| Пересдачи и комиссия | [Статья 58 закона № 273-ФЗ](https://legalacts.ru/doc/273_FZ-ob-obrazovanii/glava-6/statja-58/), [Положение УрФУ о ликвидации задолженностей](https://nti.urfu.ru/data/pages/24/Polozhenie_o_likvidacii_akadem_zadolzhennostei__785833_v1_.pdf), [Изменение № 2 к положению](https://nti.urfu.ru/data/pages/24/Izmenenija_2_O_likvidacii_akademicheskoi_zadolzhennosti.pdf) |
| Академический отпуск | [Приказ Минобрнауки России от 04.04.2025 № 303](https://edu.garant.ru/files/8/6/1300268/prikaz_ministerstva_nauki_i_visshego_obrazovaniya_rossiyskoy_federatsii_ot_4_aprelya.pdf) |
| Перевод, отчисление и восстановление | [Положение УрФУ, раздел 6](https://nti.urfu.ru/data/pages/26/prikaz_po_osnovnoj_deyatelnosti_1115_03_ot_19_12_2022_vedenie_v_dejstvie_polozhe1.pdf), [Статья 61 закона № 273-ФЗ](https://legalacts.ru/doc/273_FZ-ob-obrazovanii/glava-6/statja-61/), [Статья 62 закона № 273-ФЗ](https://legalacts.ru/doc/273_FZ-ob-obrazovanii/glava-6/statja-62/) |

### Финансы

| Тема | Источники |
| --- | --- |
| Стипендии | [Условия назначения](https://privet.urfu.ru/money), [Положение о стипендиальном обеспечении](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/stipendii/2025/SMK_PVD_6_1_01_111_2017_Polozhenie_o_stip_izm_1_6.pdf), [Приказ № 718/03 о размерах с 01.09.2026](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/stipendii/2026/Prikaz_po_osnovnoi_dejatelnosti_No0718_03_ot_26.08.2026__O_razmere_stipendii_dlja_studentov_UrFU_s_v3_.pdf) |
| Социальная стипендия и выплаты за достижения | [Социальные стипендии](https://soc.urfu.ru/ru/upravlenie-po-socialnoi-i-vospitatelnoi-rabote/socialnoe-razvitie/gosudarstvennye-socialnye-stipendii/), [Приказ № 12/03 о повышенной социальной стипендии](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/stipendii/2026/Prikaz_po_osnovnoi_dejatelnosti_No0012_03_ot_14.01.2026__Ob_ustanovlenii_gosudarstvennoi_socialn_v3_.pdf), [Повышенная стипендия за учёбу](https://urfu.ru/ru/students/study/scholarships/povyshennaja-stipendija-za-dostizhenija-v-uchebnoi-dejatelnosti/) |
| Материальная поддержка | [Положение о фонде](https://soc.urfu.ru/fileadmin/user_upload/site_15843/2026/SMK-PVD-6.1-01-23-2025_Ob_obrazovanii_i_ispolzovanii_25-procentnogo_fonda_materialnoi_podderzhk.pdf), [Памятка 2026 года](https://soc.urfu.ru/fileadmin/user_upload/site_15843/2026/Pamjatka_matpomoshch_2026.pdf), [Комиссия по распределению средств](https://soc.urfu.ru/ru/upravlenie-po-socialnoi-i-vospitatelnoi-rabote/socialnoe-razvitie/komissija-po-raspredeleniju-25-fonda-materialnoi-podderzhki/) |
| Оплата обучения | [Способы оплаты](https://ubu.urfu.ru/ru/studentu/sposoby-oplaty/), [Ответы бухгалтерии о договорах, платежах и рассрочке](https://ubu.urfu.ru/ru/kontakty/obratnaja-svjaz/top/) |

### Кампус и общежитие

| Тема | Источники |
| --- | --- |
| Заселение | [Памятка первокурснику](https://privet.urfu.ru/accommodation), [Порядок поселения](https://urfu.ru/ru/students/social/campus/), [Приказ № 724/03 на 2026/27 учебный год](https://urfu.ru/fileadmin/user_upload/common_files/students/social/campus/Prikaz_po_osnovnoi_dejatelnosti_No0724_03_ot_31.08.2026__O_poselenii_obuchajushchikhsja_i_raspredelenii_v14_.pdf) |
| Плата за общежитие | [Приказ № 819/03 для городских общежитий](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/settlement/2026/Prikaz_No0819_03_ot_01.10.2026__O_razmere_platy_v_obshch._No1-15__gorod__s_01.10.26.pdf), [Приказ № 817/03 для Новокольцовского кампуса](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/settlement/2026/Prikaz_No0817_03_ot_01.10.2026__O_razmere_platy_v_obshch._NVK_s_01.10.26.pdf) |
| Пропуск и студенческий билет | [Допуск в корпуса](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/Pamjatka_dlja_studentov_UrFU_po_dopusku_s_pomoshchju_ehlektronnykh_propuskov.pdf), [Восстановление пропуска](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/education/Porjadok_vosstanovlenija_ehlektronnogo_propuska_studenta.pdf), [Положение о студенческих билетах](https://urfu.ru/fileadmin/user_upload/common_files/students/prikaz_743_03_ot_02_09_2026_studencheskie_bilety.pdf) |
| Корпуса и аудитории | [Карта корпусов и переходов](https://privet.urfu.ru/navigation), [Обозначения аудиторий](https://privet.urfu.ru/misc) |
| Медицинское обслуживание | [Контакты медсанчасти](https://med.urfu.ru/ru/contacts/), [Порядок приёма пациентов](https://med.urfu.ru/ru/attendance/), [Поликлиника в Новокольцовском](https://med.urfu.ru/ru/poliklinika-v-novokolcovskom/) |

### Сервисы и библиотека

| Тема | Источники |
| --- | --- |
| Личный кабинет и доступ к сервисам | [Навигатор по ИТ-сервисам](https://privet.urfu.ru/it), [Получение учётной записи](https://dit.urfu.ru/ru/servisy/uchetnaja-zapis-urfu/edinaja-uchetnaja-zapis-urfu/poluchenie-edinoi-uchetnoi-zapisi/), [Модуль самообслуживания](https://dit.urfu.ru/ru/servisy/uchetnaja-zapis-urfu/edinaja-uchetnaja-zapis-urfu/polzovatelyam/instrukcija-po-rabote-v-module-samoobsluzhivanija/), [Смена пароля](https://dit.urfu.ru/ru/servisy/uchetnaja-zapis-urfu/edinaja-uchetnaja-zapis-urfu/izmenenie-parolja-u-domennoi-korporativnoi-uchetnoi-zapisi/), [Частые вопросы](https://dit.urfu.ru/ru/servisy/uchetnaja-zapis-urfu/edinaja-uchetnaja-zapis-urfu/polzovatelyam/chastye-voprosy/) |
| Интернет | [Беспроводная сеть УрФУ](https://dit.urfu.ru/ru/servisy/wi-fi/), [Интернет в общежитиях](https://dit.urfu.ru/ru/servisy/dorm/) |
| Справки | [Справка о стипендии](https://ubu.urfu.ru/ru/studentu/stipendija/spravka-o-stipendii/), [Справка об оплате обучения для вычета НДФЛ](https://ubu.urfu.ru/ru/studentu/zakazat-spravku-dlja-vycheta-ndfl/) |
| Библиотека | [Продление изданий](https://library.urfu.ru/mod/page/view.php?id=72), [Ответы на вопросы читателей](https://library.urfu.ru/mod/page/view.php?id=64) |

### Студенческая жизнь

| Тема | Источники |
| --- | --- |
| Объединения и наставничество | [Каталог студенческих организаций](https://privet.urfu.ru/orgs) |
| Спорт | [Секции, тренеры и расписание](https://sport.urfu.ru/activity/sekcii/) |
| Работа и стажировки | [Проекты «Время карьеры» и «Пик IT»](https://privet.urfu.ru/projects) |

### Сервисы из инструкций

- [Управление учётной записью](https://id.urfu.ru) · [Личный кабинет студента](https://istudent.urfu.ru/)
- [Выбор места практики](https://istudent.urfu.ru/s/uchebnaya-i-proizvodstvennaya-praktiki/) · [Платформа онлайн-курсов](https://courses.openedu.urfu.ru/)
- [Зональная научная библиотека](https://library.urfu.ru/) · [Расписание врачей](https://med.urfu.ru/ru/attendance/schedule/)
- [Каталог платных услуг](https://pay.urfu.ru/) · [Оплата по договору](https://pay.urfu.ru/direct)
