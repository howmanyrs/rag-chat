<script setup lang="ts">
/**
 * AI-ассистент базы знаний.
 *
 * Плавающая кнопка в правом нижнем углу (или Alt+A) открывает окно чата.
 * Вопрос уходит в POST ${API_BASE}/api/chat (контракт — PLAN.md, раздел 4):
 *   запрос:  { "question": "..." }
 *   ответ:   { "answer": "...", "has_context": true, "sources": [{ title, section, url, score }] }
 *
 * Адрес сервера задаётся переменной окружения VITE_API_URL
 * (по умолчанию http://localhost:8000 — там работает mock-backend, затем backend).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { withBase } from 'vitepress'

interface Source {
  title: string
  section?: string
  url: string
  score?: number
}

interface Message {
  role: 'user' | 'assistant'
  text: string
  hasContext?: boolean
  sources?: Source[]
  error?: boolean
}

const API_BASE = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')
const API_HOST = API_BASE.replace(/^https?:\/\//, '')
const REQUEST_TIMEOUT_MS = 60_000
const STORAGE_KEY = 'ai-assistant-history'

// Примеры вопросов. Поменять, когда команда выберет тему базы знаний.
const EXAMPLES = [
  'Что такое RAG и зачем он нужен?',
  'Чем векторная база отличается от обычной?',
  'Зачем нужны генераторы статических сайтов?'
]

const open = ref(false)
const input = ref('')
const loading = ref(false)
const messages = ref<Message[]>([])
const listEl = ref<HTMLElement | null>(null)
const inputEl = ref<HTMLTextAreaElement | null>(null)
let controller: AbortController | null = null

const canSend = computed(() => input.value.trim().length > 0 && !loading.value)

// ---------- Простой Markdown: **жирный**, `код`, списки, переносы ----------
function escapeHtml(s: string) {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function inline(s: string) {
  return s
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

function renderMarkdown(text: string) {
  const lines = escapeHtml(text).split('\n')
  let html = ''
  let list: 'ul' | 'ol' | null = null
  const closeList = () => {
    if (list) html += `</${list}>`
    list = null
  }
  for (const line of lines) {
    const ul = line.match(/^\s*[-*]\s+(.*)$/)
    const ol = line.match(/^\s*\d+[.)]\s+(.*)$/)
    if (ul || ol) {
      const kind = ul ? 'ul' : 'ol'
      if (list !== kind) {
        closeList()
        html += `<${kind}>`
        list = kind
      }
      html += `<li>${inline((ul ?? ol)![1])}</li>`
    } else {
      closeList()
      if (line.trim()) html += `<p>${inline(line)}</p>`
    }
  }
  closeList()
  return html
}

// ---------- Ссылки на источники ----------
function isExternal(url: string) {
  return /^https?:\/\//.test(url)
}

function sourceHref(url: string) {
  return isExternal(url) ? url : withBase(url)
}

function onSourceClick() {
  // На телефоне окно чата закрывает всю страницу — убираем его, чтобы была видна статья
  if (window.matchMedia('(max-width: 640px)').matches) open.value = false
}

// ---------- Отправка вопроса ----------
async function ask(question: string) {
  const q = question.trim()
  if (!q || loading.value) return

  messages.value.push({ role: 'user', text: q })
  input.value = ''
  loading.value = true
  scrollDown()

  controller = new AbortController()
  const timer = setTimeout(() => controller?.abort(), REQUEST_TIMEOUT_MS)

  try {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q }),
      signal: controller.signal
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    messages.value.push({
      role: 'assistant',
      text: String(data.answer ?? ''),
      hasContext: data.has_context !== false,
      sources: Array.isArray(data.sources) ? data.sources : []
    })
  } catch (e) {
    const aborted = (e as Error).name === 'AbortError'
    messages.value.push({
      role: 'assistant',
      error: true,
      text: aborted
        ? 'Сервер ассистента не ответил вовремя. Попробуйте ещё раз.'
        : `Сервер ассистента (${API_HOST}) недоступен. Проверьте, что бэкенд запущен, и попробуйте снова.`
    })
  } finally {
    clearTimeout(timer)
    controller = null
    loading.value = false
    scrollDown()
    focusInput()
  }
}

function submit() {
  if (canSend.value) ask(input.value)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

function clearChat() {
  controller?.abort()
  messages.value = []
  focusInput()
}

// ---------- Открытие / закрытие ----------
function toggle() {
  open.value = !open.value
}

function scrollDown() {
  nextTick(() => {
    if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
  })
}

function focusInput() {
  nextTick(() => inputEl.value?.focus())
}

watch(open, (v) => {
  if (v) {
    scrollDown()
    focusInput()
  }
})

function onGlobalKey(e: KeyboardEvent) {
  // Alt+A (на Mac — Option+A); проверяем e.code, т.к. Option меняет символ
  if (e.altKey && e.code === 'KeyA') {
    e.preventDefault()
    toggle()
  } else if (e.key === 'Escape' && open.value) {
    open.value = false
  }
}

// ---------- История текущей сессии ----------
onMounted(() => {
  try {
    const saved = sessionStorage.getItem(STORAGE_KEY)
    if (saved) messages.value = JSON.parse(saved)
  } catch {
    /* повреждённая история — просто начинаем заново */
  }
  window.addEventListener('keydown', onGlobalKey)
})

onBeforeUnmount(() => window.removeEventListener('keydown', onGlobalKey))

watch(
  messages,
  (v) => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(v))
    } catch {
      /* приватный режим и т.п. — без сохранения */
    }
  },
  { deep: true }
)
</script>

<template>
  <div class="ai-widget">
    <Transition name="ai-panel">
      <section
        v-if="open"
        class="ai-panel"
        role="dialog"
        aria-label="AI-ассистент базы знаний"
      >
        <header class="ai-header">
          <div>
            <div class="ai-title">Ассистент</div>
            <div class="ai-subtitle">Отвечает по статьям базы знаний</div>
          </div>
          <div class="ai-header-actions">
            <button
              v-if="messages.length"
              class="ai-icon-btn"
              type="button"
              title="Очистить диалог"
              aria-label="Очистить диалог"
              @click="clearChat"
            >
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M4 7h16M10 11v6M14 11v6M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-12M9 7V4h6v3" /></svg>
            </button>
            <button
              class="ai-icon-btn"
              type="button"
              title="Закрыть (Esc)"
              aria-label="Закрыть"
              @click="open = false"
            >
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M6 6l12 12M18 6L6 18" /></svg>
            </button>
          </div>
        </header>

        <div ref="listEl" class="ai-messages" aria-live="polite">
          <div v-if="!messages.length" class="ai-empty">
            <p>Задайте вопрос — ассистент найдёт ответ в статьях и покажет, откуда он его взял.</p>
            <div class="ai-examples-label">Примеры вопросов</div>
            <div class="ai-examples">
              <button
                v-for="ex in EXAMPLES"
                :key="ex"
                type="button"
                class="ai-chip"
                @click="ask(ex)"
              >
                {{ ex }}
              </button>
            </div>
          </div>

          <template v-for="(m, i) in messages" :key="i">
            <div v-if="m.role === 'user'" class="ai-msg ai-msg-user">{{ m.text }}</div>

            <div
              v-else
              class="ai-msg ai-msg-bot"
              :class="{ 'is-error': m.error, 'no-context': !m.error && m.hasContext === false }"
            >
              <div v-if="!m.error && m.hasContext === false" class="ai-badge">Нет в базе знаний</div>
              <div class="ai-text" v-html="renderMarkdown(m.text)" />

              <div v-if="m.sources?.length" class="ai-sources">
                <div class="ai-sources-label">Источники</div>
                <a
                  v-for="(s, j) in m.sources"
                  :key="j"
                  class="ai-source"
                  :href="sourceHref(s.url)"
                  :target="isExternal(s.url) ? '_blank' : undefined"
                  :rel="isExternal(s.url) ? 'noopener' : undefined"
                  @click="onSourceClick"
                >
                  <span class="ai-source-title">{{ s.title }}</span>
                  <span v-if="s.section" class="ai-source-section">{{ s.section }}</span>
                </a>
              </div>
            </div>
          </template>

          <div v-if="loading" class="ai-msg ai-msg-bot ai-typing" aria-label="Ассистент печатает">
            <span /><span /><span />
          </div>
        </div>

        <form class="ai-input" @submit.prevent="submit">
          <textarea
            ref="inputEl"
            v-model="input"
            rows="1"
            placeholder="Ваш вопрос…"
            aria-label="Ваш вопрос"
            @keydown="onKeydown"
          />
          <button class="ai-send" type="submit" :disabled="!canSend" aria-label="Отправить">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M12 19V5M5 12l7-7 7 7" /></svg>
          </button>
        </form>
      </section>
    </Transition>

    <button
      class="ai-fab"
      :class="{ 'is-open': open }"
      type="button"
      :aria-expanded="open"
      title="Спросить ассистента (Alt+A)"
      @click="toggle"
    >
      <svg v-if="!open" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" d="M4 5h16v11H9l-5 4z" /></svg>
      <svg v-else viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M6 6l12 12M18 6L6 18" /></svg>
      <span class="ai-fab-label">{{ open ? 'Закрыть' : 'Спросить' }}</span>
    </button>
  </div>
</template>

<style scoped>
.ai-widget {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 100;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 12px;
  font-family: var(--vp-font-family-base);
}

/* ---------- Кнопка ---------- */
.ai-fab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 44px;
  padding: 0 18px 0 16px;
  border-radius: 999px;
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #fff);
  font-size: 14px;
  font-weight: 500;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.12);
  transition: background-color 0.2s, transform 0.1s;
}

.ai-fab:hover {
  background: var(--vp-c-brand-2);
}

.ai-fab:active {
  transform: scale(0.97);
}

.ai-fab.is-open {
  background: var(--vp-c-text-1);
  color: var(--vp-c-bg);
}

/* ---------- Окно ---------- */
.ai-panel {
  display: flex;
  flex-direction: column;
  width: 380px;
  height: min(600px, calc(100vh - 120px));
  background: var(--vp-c-bg);
  border: 1px solid var(--vp-c-border);
  border-radius: 14px;
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.12);
  overflow: hidden;
}

.ai-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 12px 14px 18px;
  border-bottom: 1px solid var(--vp-c-divider);
}

.ai-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--vp-c-text-1);
}

.ai-subtitle {
  font-size: 12px;
  color: var(--vp-c-text-3);
}

.ai-header-actions {
  display: flex;
  gap: 2px;
}

.ai-icon-btn {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  color: var(--vp-c-text-2);
}

.ai-icon-btn:hover {
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-1);
}

/* ---------- Сообщения ---------- */
.ai-messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ai-empty p {
  margin: 0 0 16px;
  font-size: 14px;
  line-height: 1.6;
  color: var(--vp-c-text-2);
}

.ai-examples-label,
.ai-sources-label {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--vp-c-text-3);
  margin-bottom: 8px;
}

.ai-examples {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ai-chip {
  text-align: left;
  padding: 8px 12px;
  border: 1px solid var(--vp-c-border);
  border-radius: 8px;
  font-size: 13px;
  color: var(--vp-c-text-1);
  transition: border-color 0.15s, color 0.15s;
}

.ai-chip:hover {
  border-color: var(--vp-c-brand-1);
  color: var(--vp-c-brand-1);
}

.ai-msg {
  max-width: 88%;
  font-size: 14px;
  line-height: 1.55;
  border-radius: 12px;
  padding: 9px 13px;
  overflow-wrap: anywhere;
}

.ai-msg-user {
  align-self: flex-end;
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #fff);
  white-space: pre-wrap;
  border-bottom-right-radius: 4px;
}

.ai-msg-bot {
  align-self: flex-start;
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-1);
  border-bottom-left-radius: 4px;
}

.ai-msg-bot.no-context {
  background: transparent;
  border: 1px dashed var(--vp-c-border);
}

.ai-msg-bot.is-error {
  background: transparent;
  border: 1px solid var(--vp-c-danger-1);
  color: var(--vp-c-danger-1);
}

.ai-badge {
  display: inline-block;
  margin-bottom: 4px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--vp-c-text-3);
}

.ai-text :deep(p) {
  margin: 0;
}

.ai-text :deep(p + p) {
  margin-top: 6px;
}

.ai-text :deep(ul),
.ai-text :deep(ol) {
  margin: 4px 0;
  padding-left: 20px;
}

.ai-text :deep(ul) {
  list-style: disc;
}

.ai-text :deep(ol) {
  list-style: decimal;
}

.ai-text :deep(code) {
  font-family: var(--vp-font-family-mono);
  font-size: 12.5px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--vp-c-bg);
}

/* ---------- Источники ---------- */
.ai-sources {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--vp-c-divider);
}

.ai-source {
  display: flex;
  flex-direction: column;
  padding: 7px 10px;
  margin-top: 6px;
  border-radius: 8px;
  background: var(--vp-c-bg);
  border: 1px solid var(--vp-c-border);
  text-decoration: none;
  transition: border-color 0.15s;
}

.ai-source:hover {
  border-color: var(--vp-c-brand-1);
}

.ai-source-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--vp-c-brand-1);
}

.ai-source-section {
  font-size: 12px;
  color: var(--vp-c-text-3);
}

/* ---------- Индикатор загрузки ---------- */
.ai-typing {
  display: flex;
  gap: 4px;
  padding: 13px 14px;
}

.ai-typing span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--vp-c-text-3);
  animation: ai-blink 1.2s infinite ease-in-out;
}

.ai-typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.ai-typing span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes ai-blink {
  0%, 80%, 100% { opacity: 0.25; }
  40% { opacity: 1; }
}

/* ---------- Поле ввода ---------- */
.ai-input {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 12px;
  border-top: 1px solid var(--vp-c-divider);
}

.ai-input textarea {
  flex: 1;
  resize: none;
  max-height: 120px;
  min-height: 38px;
  padding: 8px 12px;
  border: 1px solid var(--vp-c-border);
  border-radius: 10px;
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  font: inherit;
  font-size: 14px;
  line-height: 1.45;
  field-sizing: content;
}

.ai-input textarea:focus {
  outline: none;
  border-color: var(--vp-c-brand-1);
}

.ai-send {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #fff);
  transition: background-color 0.15s, opacity 0.15s;
}

.ai-send:hover:not(:disabled) {
  background: var(--vp-c-brand-2);
}

.ai-send:disabled {
  opacity: 0.35;
  cursor: default;
}

/* ---------- Анимация окна ---------- */
.ai-panel-enter-active,
.ai-panel-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
  transform-origin: bottom right;
}

.ai-panel-enter-from,
.ai-panel-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.98);
}

/* ---------- Телефон: окно на весь экран ---------- */
@media (max-width: 640px) {
  .ai-widget {
    right: 16px;
    bottom: 16px;
  }

  .ai-panel {
    position: fixed;
    inset: 0;
    width: 100%;
    height: 100%;
    height: 100dvh;
    border: none;
    border-radius: 0;
  }

  .ai-fab.is-open {
    display: none;
  }

  .ai-msg {
    max-width: 92%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ai-panel-enter-active,
  .ai-panel-leave-active,
  .ai-typing span {
    transition: none;
    animation: none;
  }
}
</style>
