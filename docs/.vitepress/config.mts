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
      { text: 'Финансы', link: '/finance/scholarships' },
      { text: 'Кампус', link: '/campus/dormitory' },
      { text: 'Сервисы', link: '/services/account' },
      ...existing([{ text: 'Студенческая жизнь', link: '/life/organizations' }])
    ],

    sidebar: [
      {
        text: 'Учёба',
        items: existing([
          { text: 'Балльно-рейтинговая система (БРС)', link: '/study/brs' },
          { text: 'Онлайн-курсы и прокторинг', link: '/study/online-courses' },
          { text: 'Практика студентов', link: '/study/internship' },
          { text: 'Международный обмен', link: '/study/exchange' },
          { text: 'Военный учебный центр', link: '/study/military-training' }
        ])
      },
      {
        text: 'Пересдачи, отпуск и перевод',
        items: existing([
          { text: 'Пересдачи и комиссия', link: '/study/retakes' },
          { text: 'Академический отпуск', link: '/study/academic-leave' },
          { text: 'Перевод на другую программу', link: '/study/transfer' },
          { text: 'Отчисление и восстановление', link: '/study/expulsion-reinstatement' }
        ])
      },
      {
        text: 'Финансы',
        items: existing([
          { text: 'Стипендии', link: '/finance/scholarships' },
          { text: 'Материальная поддержка', link: '/finance/material-support' },
          { text: 'Оплата обучения', link: '/finance/tuition' }
        ])
      },
      {
        text: 'Кампус и общежитие',
        items: existing([
          { text: 'Заселение и плата за общежитие', link: '/campus/dormitory' },
          { text: 'Пропуск и студенческий билет', link: '/campus/pass-and-student-card' },
          { text: 'Корпуса и аудитории', link: '/campus/navigation' },
          { text: 'Медицинское обслуживание', link: '/campus/healthcare' }
        ])
      },
      {
        text: 'Сервисы',
        items: existing([
          { text: 'Учётная запись и Wi-Fi', link: '/services/account' },
          { text: 'Справки и документы', link: '/services/certificates' },
          { text: 'Библиотека', link: '/services/library' }
        ])
      },
      {
        text: 'Студенческая жизнь',
        items: existing([
          { text: 'Студенческие организации', link: '/life/organizations' },
          { text: 'Секции и физкультура', link: '/life/sports' },
          { text: 'Стажировки и работа', link: '/life/career' }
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
