# Быстрый старт: запуск сайта на VitePress

Краткая инструкция, как поднять базу знаний локально сразу после клонирования репозитория.

## 1. Требования
- Установленный **Node.js 20+** (вместе с `npm`). Проверить: `node -v && npm -v`.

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

1. Запустите `mock-backend/` (или основной `backend/`) на порту `8000`:
   ```bash
   uv run --directory mock-backend uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```
2. Запустите сайт: `npm run docs:dev` и откройте `http://localhost:5173`.
3. Нажмите «Спросить базу» и задайте вопрос.

**Другой адрес бэкенда** задаётся переменной `VITE_API_URL` (по умолчанию `http://localhost:8000`):

```bash
VITE_API_URL=http://192.168.1.10:8000 npm run docs:dev
VITE_API_URL=http://192.168.1.10:8000 npm run docs:build
```

Код: `docs/.vitepress/theme/components/AiAssistantWidget.vue` (примеры вопросов — массив `EXAMPLE_QUESTIONS`), подключение — слот `layout-bottom` в `docs/.vitepress/theme/index.ts`.

## 5. Оформление

- Цвета, типографика, меню и таблицы — `docs/.vitepress/theme/custom.css` (тема «монохром + синий акцент», светлая и тёмная).
- Список разделов на главной — компонент `DomainGrid.vue`. Он строится автоматически из `sidebar` в `docs/.vitepress/config.mts`.

## 6. Как дальше работать с VitePress

1. **Добавить новую статью:** создайте `.md`-файл в папке нужного раздела, например `docs/ai/embeddings.md`. Страница автоматически станет доступна по адресу `/ai/embeddings`.
2. **Добавить статью в боковое меню:** добавьте пункт `{ text: 'Эмбеддинги', link: '/ai/embeddings' }` в массив `sidebar` файла `docs/.vitepress/config.mts`.
3. **Настроить стили и цвета:** редактируйте CSS-переменные и правила в `docs/.vitepress/theme/custom.css`.
4. **Виджет AI-чата** уже подключён — см. раздел 4 выше.
