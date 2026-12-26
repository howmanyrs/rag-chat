import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitepress'

const docsDir = fileURLToPath(new URL('..', import.meta.url))

/** Оставляет в меню только написанные страницы: пункт появится сам, когда файл добавят в docs/. */
function existing(items: { text: string; link: string }[]) {
  return items.filter((item) => existsSync(`${docsDir}${item.link}.md`))
}

export default defineConfig({
  lang: 'ru-RU',
  title: 'База знаний УрФУ',
  description: 'Правила и сервисы УрФУ для студентов: учёба, стипендии, общежитие. С ассистентом, который отвечает по статьям',
  cleanUrls: true,

  themeConfig: {
    nav: [
      { text: 'Главная', link: '/' },
      { text: 'Учёба', link: '/study/brs' },
      { text: 'Стипендии и выплаты', link: '/finance/scholarships' },
      { text: 'Кампус и сервисы', link: '/campus/dormitory' }
    ],

    sidebar: [
      {
        text: 'Учёба',
        items: existing([
          { text: 'Балльно-рейтинговая система (БРС)', link: '/study/brs' },
          { text: 'Онлайн-курсы и прокторинг', link: '/study/online-courses' },
          { text: 'Практика студентов', link: '/study/internship' }
        ])
      },
      {
        text: 'Задолженности, отпуск и перевод',
        items: existing([
          { text: 'Пересдача экзамена и зачёта', link: '/study/retakes' },
          { text: 'Комиссия по академической задолженности', link: '/study/academic-debt-committee' },
          { text: 'Академический отпуск', link: '/study/academic-leave' },
          { text: 'Перевод на другую программу', link: '/study/transfer' },
          { text: 'Отчисление и восстановление', link: '/study/expulsion-reinstatement' }
        ])
      },
      {
        text: 'Стипендии и выплаты',
        items: existing([
          { text: 'Стипендии студентов', link: '/finance/scholarships' },
          { text: 'Материальная поддержка', link: '/finance/material-support' }
        ])
      },
      {
        text: 'Кампус и общежитие',
        items: existing([
          { text: 'Поселение в общежитие', link: '/campus/dormitory' },
          { text: 'Пропуск и студенческий билет', link: '/campus/pass-and-student-card' }
        ])
      },
      {
        text: 'Сервисы',
        items: existing([
          { text: 'Учётная запись и Wi‑Fi', link: '/services/account' }
        ])
      },
      {
        text: 'Искусственный интеллект и поиск',
        collapsed: true,
        items: existing([
          { text: 'Поисково-дополненная генерация (RAG)', link: '/ai/rag' },
          { text: 'Векторные базы данных', link: '/ai/vector-databases' }
        ])
      },
      {
        text: 'Веб-технологии',
        collapsed: true,
        items: existing([
          { text: 'Генераторы статических сайтов', link: '/web/static-site-generators' }
        ])
      }
    ].filter((section) => section.items.length > 0),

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
