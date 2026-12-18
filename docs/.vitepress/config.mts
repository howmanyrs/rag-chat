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
      provider: 'local',
      options: {
        translations: {
          button: { buttonText: 'Поиск', buttonAriaLabel: 'Поиск' },
          modal: {
            displayDetails: 'Показать подробности',
            resetButtonTitle: 'Сбросить',
            backButtonTitle: 'Закрыть',
            noResultsText: 'Ничего не найдено по запросу',
            footer: {
              selectText: 'выбрать',
              navigateText: 'перейти',
              closeText: 'закрыть'
            }
          }
        }
      }
    },

    socialLinks: [
      { icon: 'github', link: 'https://github.com/howmanyrs/rag-chat' }
    ],

    editLink: {
      pattern: 'https://github.com/howmanyrs/rag-chat/edit/main/docs/:path',
      text: 'Предложить правку на GitHub'
    },

    footer: {
      message: 'Проектный практикум · База знаний с RAG-ассистентом'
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
    notFound: {
      title: 'Страница не найдена',
      quote: 'Возможно, её переместили или ещё не написали.',
      linkText: 'На главную'
    },
    returnToTopLabel: 'Наверх'
  }
})
