import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'ru-RU',
  title: 'База знаний',
  description: 'База знаний на VitePress со встроенным RAG-ассистентом',
  cleanUrls: true,

  themeConfig: {
    nav: [
      { text: 'Главная', link: '/' },
      { text: 'RAG и поиск', link: '/ai/rag' },
      { text: 'Веб-технологии', link: '/web/static-site-generators' }
    ],

    sidebar: [
      {
        text: 'Искусственный интеллект и поиск',
        items: [
          { text: 'Поисково-дополненная генерация (RAG)', link: '/ai/rag' },
          { text: 'Векторные базы данных', link: '/ai/vector-databases' }
        ]
      },
      {
        text: 'Веб-технологии',
        items: [
          { text: 'Генераторы статических сайтов', link: '/web/static-site-generators' }
        ]
      }
    ],

    search: {
      provider: 'local'
    },

    outline: {
      level: [2, 3],
      label: 'На этой странице'
    },

    docFooter: {
      prev: 'Предыдущая страница',
      next: 'Следующая страница'
    },

    darkModeSwitchLabel: 'Тема',
    lightModeSwitchTitle: 'Переключить на светлую тему',
    darkModeSwitchTitle: 'Переключить на тёмную тему',
    sidebarMenuLabel: 'Меню',
    returnToTopLabel: 'Наверх'
  }
})
