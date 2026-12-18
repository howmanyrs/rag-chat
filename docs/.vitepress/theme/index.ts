import { h } from 'vue'
import type { Theme } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import AiAssistantWidget from './components/AiAssistantWidget.vue'
import DomainGrid from './components/DomainGrid.vue'
import './custom.css'

export default {
  extends: DefaultTheme,
  Layout: () => {
    return h(DefaultTheme.Layout, null, {
      // Виджет AI-ассистента — на всех страницах сайта
      'layout-bottom': () => h(AiAssistantWidget)
    })
  },
  enhanceApp({ app }) {
    // <DomainGrid /> можно использовать в любом .md (сейчас — на главной)
    app.component('DomainGrid', DomainGrid)
  }
} satisfies Theme
