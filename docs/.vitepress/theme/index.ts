import { h } from 'vue'
import type { Theme } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import './custom.css'

export default {
  extends: DefaultTheme,
  Layout: () => {
    return h(DefaultTheme.Layout, null, {
      // Сюда на следующем шаге подключается Vue-виджет AI-ассистента:
      // 'layout-bottom': () => h(AiAssistantWidget)
    })
  }
} satisfies Theme
