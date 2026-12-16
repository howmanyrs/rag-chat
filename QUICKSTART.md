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

## 4. Как дальше работать с VitePress

1. **Добавить новую статью:** создайте `.md`-файл в папке нужного раздела, например `docs/ai/embeddings.md`. Страница автоматически станет доступна по адресу `/ai/embeddings`.
2. **Добавить статью в боковое меню:** добавьте пункт `{ text: 'Эмбеддинги', link: '/ai/embeddings' }` в массив `sidebar` файла `docs/.vitepress/config.mts`.
3. **Настроить стили и цвета:** редактируйте CSS-переменные и правила в `docs/.vitepress/theme/custom.css`.
4. **Подключить Vue-виджет AI-чата:** добавьте компонент `AiAssistantWidget.vue` в `docs/.vitepress/theme/components/` и подключите его в слот `'layout-bottom'` в `docs/.vitepress/theme/index.ts`.
