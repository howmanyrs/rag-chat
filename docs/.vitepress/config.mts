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
      { text: 'Кампус', link: '/campus/dormitory' },
      { text: 'Сервисы', link: '/services/account' }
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
          { text: 'Размеры и сроки выплат', link: '/finance/scholarships' },
          { text: 'Академическая стипендия', link: '/finance/academic-scholarship' },
          { text: 'Повышенная стипендия за учёбу', link: '/finance/enhanced-scholarship' },
          { text: 'Социальная стипендия', link: '/finance/social-scholarship' },
          { text: 'Материальная поддержка бюджетников', link: '/finance/material-support' },
          { text: 'Материальная помощь контрактникам', link: '/finance/contract-support' }
        ])
      },
      {
        text: 'Кампус и общежитие',
        items: existing([
          { text: 'Поселение в общежитие', link: '/campus/dormitory' },
          { text: 'Плата за общежитие', link: '/campus/dormitory-fees' },
          { text: 'Электронный пропуск', link: '/campus/access-pass' },
          { text: 'Студенческий билет', link: '/campus/student-card' }
        ])
      },
      {
        text: 'Сервисы',
        items: existing([
          { text: 'Учётная запись и пароль', link: '/services/account' },
          { text: 'Корпоративная почта и онлайн-курсы', link: '/services/email-and-courses' },
          { text: 'Wi-Fi и интернет', link: '/services/wifi' },
          { text: 'Выдача и продление книг', link: '/services/library' }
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
