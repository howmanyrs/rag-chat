# Запуск VitePress и RAG-ассистента

Краткая инструкция, как поднять базу знаний локально сразу после клонирования репозитория.

## 1. Требования
- Установленный **Node.js 20+** (вместе с `npm`). Проверить: `node -v && npm -v`.
- Для бэкенда нужны **uv** и **Python 3.11–3.14**. Для генерации ответов нужен ключ к **OpenAI API** или другому OpenAI-compatible серверу Chat Completions (например, [OpenRouter](https://openrouter.ai/docs/quickstart)), модель которого умеет возвращать JSON с полями `answer` и `source_ids`. Вызовы внешнего API оплачиваются по тарифам выбранного провайдера; при желании можно подключить локальный совместимый сервер.

## 2. Запуск сайта локально (режим разработки)

```bash
git clone https://github.com/howmanyrs/rag-chat.git
cd rag-chat
npm install
npm run docs:dev
```

После запуска откройте в браузере адрес **`http://localhost:5173`** — любые правки в статьях и CSS отображаются мгновенно.

## 3. Проверка стендовой сборки (build + preview)

```bash
npm run docs:build     # собирает статику в docs/.vitepress/dist и проверяет битые ссылки
npm run docs:preview   # раздаёт собранный сайт на http://localhost:8080
```

## 4. AI-ассистент (виджет чата)

На каждой странице в правом нижнем углу есть кнопка **«Спросить базу»** (или `Alt+A` / `Option+A`). Виджет отправляет REST-запросы на `POST http://localhost:8000/api/chat` и проверяет статус через `GET /api/stats` (контракт — в [API_CONTRACT.md](./API_CONTRACT.md)).

Из корня репозитория в отдельном терминале подготовьте бэкенд.

```bash
uv sync --directory backend --locked
cp -n backend/.env.example backend/.env
```

Настройте серверные переменные в `backend/.env` (или в переменных окружения процесса бэкенда). Файл `backend/.env` исключён из Git. Храните `OPENAI_API_KEY`, `OPENAI_BASE_URL` и `OPENAI_MODEL` только на сервере — переменные `VITE_*` попадают в клиентскую сборку.

- **Стандартный OpenAI:** оставьте `OPENAI_BASE_URL=` пустым (SDK использует `https://api.openai.com/v1`), задайте ключ в `OPENAI_API_KEY` и оставьте модель по умолчанию `OPENAI_MODEL=gpt-6-luna` (или укажите другую модель OpenAI, поддерживающую Chat Completions).
- **OpenRouter или другой совместимый провайдер:** задайте три переменные вместе — `OPENAI_BASE_URL=https://openrouter.ai/api/v1`, ключ этого провайдера в `OPENAI_API_KEY` и его имя модели `OPENAI_MODEL=<provider>/<model>` (см. шаблон `backend/.env.example`). URL проверяется как абсолютный `http(s)://...`, префикс пути сохраняется, `/v1` автоматически не дописывается.
- **Миграция существующего `backend/.env`:** если в файле ранее была указана `OPENAI_MODEL=gpt-6.2-sol`, замените её на модель для Chat Completions (например, `gpt-6-luna` для OpenAI или `<provider>/<model>` для OpenRouter) либо удалите строку, чтобы использовалось значение по умолчанию.
- **Смена провайдера и перезапуск:** при изменении `OPENAI_BASE_URL` обязательно обновите соответствующие ему `OPENAI_API_KEY` и `OPENAI_MODEL`, после чего перезапустите процесс `uvicorn` (или стенд) — настройки читаются при старте.
- **Передача данных:** выбранный сервер LLM получает текст вопроса, до шести последних реплик истории (до 2000 символов каждая) и найденные фрагменты статей. Не отправляйте конфиденциальные материалы стороннему провайдеру без разрешения.

Необязательный пример для локальной [Ollama](https://docs.ollama.com/api/openai-compatibility), запущенной на той же машине, что и бэкенд:

```dotenv
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_MODEL=<имя установленной модели>
OPENAI_API_KEY=ollama
```

Значение `OPENAI_API_KEY=ollama` — фиктивное (нужно клиенту OpenAI SDK, чтобы включить режим генерации). Выбранная локальная модель должна поддерживать Chat Completions с ролями `system`/`user` и возвращать строго JSON вида `{"answer":"…","source_ids":[1]}` (или `{"answer":"","source_ids":[]}`).

```bash
uv run --directory backend --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

При первом запуске FastEmbed загружает модель `intfloat/multilingual-e5-small` из Hugging Face в `backend/.cache/fastembed/` (около 490 МБ). Дождитесь сообщения `Application startup complete`. Запускайте один процесс API на каталог локального Qdrant. Откройте сайт, нажмите «Спросить базу» и задайте вопрос «Как работает чанкинг в RAG?». В ответе можно открыть раздел статьи по карточке источника.

После правки статей переиндексируйте базу и проверьте статистику.

```bash
curl -sS -X POST http://localhost:8000/api/reindex
curl -sS http://localhost:8000/api/stats
curl -sS http://localhost:8000/api/chat -H 'Content-Type: application/json' \
  -d '{"question":"Как работает чанкинг в RAG?"}'
```

У основного сервиса в статистике `backend` равен `rag`. В режиме без `OPENAI_API_KEY` сервис запускается и сохраняет работу `/api/stats`, `/api/reindex` и поиска: вопросы без подходящих статей вернут `has_context: false`, а запрос с найденными фрагментами, требующий генерации, вернёт HTTP 503 с подсказкой про `OPENAI_API_KEY`. Для разработки интерфейса с тестовыми ответами на этом же порту можно запустить `uv run --directory mock-backend uvicorn main:app --port 8000`.

Для проверки API, настроек и переиндексации выполните `uv run --directory backend --locked pytest -q`. Тесты работают с временным Qdrant и подменой HTTP-транспорта OpenAI-compatible Chat Completions API (`httpx2.MockTransport`), загрузка весов и ключ для них не нужны.

Если порт `8000` занят, запустите API на свободном порту и передайте его адрес виджету. Команды для бэкенда и сайта выполняются в двух терминалах.

```bash
uv run --directory backend --locked uvicorn app.main:app --host 127.0.0.1 --port 8001
```

```bash
VITE_API_URL=http://127.0.0.1:8001 npm run docs:dev
```

Для стенда адрес API задаётся на этапе сборки.

```bash
VITE_API_URL=http://127.0.0.1:8001 npm run docs:build
npm run docs:preview
```

Код: `docs/.vitepress/theme/components/AiAssistantWidget.vue` (примеры вопросов — массив `EXAMPLE_QUESTIONS`), подключение — слот `layout-bottom` в `docs/.vitepress/theme/index.ts`.

## 5. Стенд с автоматическим обновлением из Git {#stand}

Используйте отдельную чистую копию проекта с доступом на чтение к `origin` без интерактивного ввода пароля. Нужны Linux с Bash, `flock`, `curl`, Git, Python 3, uv и npm. Для генерации ответов настройте ключ по разделу 4.

Из корня копии стенда в ветке `main` выполните

```bash
npm ci
./scripts/start_stand.sh
```

Сайт откроется на `http://localhost:8080`, API — на `http://127.0.0.1:8000`. Скрипт проверяет `origin/main` при запуске и затем каждые 10 секунд. Для демонстрации можно ускорить опрос и выбрать порт API, если `8000` занят.

```bash
POLL_INTERVAL=2 API_PORT=8001 ./scripts/start_stand.sh
```

Чтобы проверить синхронизацию до слияния в `main`, используйте отдельную копию с локальной веткой `feat/rag-backend` и запустите `SYNC_BRANCH=feat/rag-backend ./scripts/start_stand.sh`. Стенд следит за одноимённой веткой на `origin`. При локальных правках или расхождении истории скрипт приостанавливает обновление и пишет причину в терминал.

Из другой копии проекта отправьте новую статью `docs/ai/example.md` в отслеживаемую ветку. Дождитесь в логе `vitepress build (OK)` и `/api/reindex (OK)`. Обновите страницу `/ai/example` и спросите чат о факте из статьи. При ошибке сборки стенд сохранит предыдущую версию сайта и пропустит переиндексацию. Ошибку можно исправить следующим коммитом.

Остановите стенд сочетанием `Ctrl+C`. Для уже запущенного API доступен отдельный процесс `./scripts/git_sync.sh`. Он обновляет сборку и индекс. Если вы запустили preview вручную, перезапустите его для загрузки новых маршрутов. Автоматический перезапуск preview выполняет `start_stand.sh`.

Для автономной проверки на временном Git-репозитории запустите `bash scripts/test_git_sync.sh`. Тест имитирует сборку и ответы API и проверяет восстановление после сбоев.

## 6. Оформление

- Цвета, типографика, меню и таблицы — `docs/.vitepress/theme/custom.css` (тема «монохром + синий акцент», светлая и тёмная).
- Список разделов на главной — компонент `DomainGrid.vue`. Он строится автоматически из `sidebar` в `docs/.vitepress/config.mts`.

## 7. Как дальше работать с VitePress

1. **Добавить новую статью:** создайте `.md`-файл в папке нужного раздела, например `docs/ai/embeddings.md`. Страница автоматически станет доступна по адресу `/ai/embeddings`.
2. **Добавить статью в боковое меню:** добавьте пункт `{ text: 'Эмбеддинги', link: '/ai/embeddings' }` в массив `sidebar` файла `docs/.vitepress/config.mts`.
3. **Настроить стили и цвета:** редактируйте CSS-переменные и правила в `docs/.vitepress/theme/custom.css`.
4. **Виджет AI-чата** уже подключён — см. раздел 4 выше.
