<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vitepress'
import type {
  ChatHistoryItem,
  ChatRequest,
  ChatResponse,
  SourceItem,
  StatsResponse,
} from '../types/api'

interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  hasContext?: boolean
  sources?: SourceItem[]
  isError?: boolean
}

const API_BASE = (
  import.meta.env.VITE_API_URL || 'http://localhost:8000'
).replace(/\/+$/, '')

const STORAGE_KEY = 'rag-chat-messages-v1'
const MAX_HISTORY_ITEMS = 6

const EXAMPLE_QUESTIONS = [
  'Какая стипендия у студента, сдавшего сессию на «отлично»?',
  'Что делать, если я потерял электронный пропуск?',
  'Сколько баллов БРС нужно для оценки «хорошо»?',
]

const router = useRouter()

const isOpen = ref(false)
const inputText = ref('')
const isLoading = ref(false)
const messages = ref<UiMessage[]>([])
const stats = ref<StatsResponse | null>(null)
const backendOnline = ref<boolean | null>(null)

const messagesEl = ref<HTMLElement | null>(null)
const inputEl = ref<HTMLTextAreaElement | null>(null)

const statusLabel = computed(() => {
  if (backendOnline.value === null) return 'Проверка API…'
  if (!backendOnline.value || !stats.value) return `Офлайн (${API_BASE})`
  const mode = stats.value.backend === 'rag' ? 'RAG' : 'mock'
  return `${mode} · ${stats.value.total_articles} ст.`
})

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatInline(escaped: string): string {
  return escaped
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])_([^_]+)_(?=$|[\s).,!?:;])/g, '$1<em>$2</em>')
    .replace(/(^|[\s(])\*([^*]+)\*(?=$|[\s).,!?:;])/g, '$1<em>$2</em>')
}

function renderMarkdown(raw: string): string {
  const escaped = escapeHtml(raw.trim())
  if (!escaped) return ''

  const blocks = escaped.split(/\n{2,}/)
  return blocks
    .map((block) => {
      const lines = block.split('\n').map((l) => l.trimEnd())

      if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
        const items = lines
          .map((l) => `<li>${formatInline(l.replace(/^\s*[-*]\s+/, ''))}</li>`)
          .join('')
        return `<ul>${items}</ul>`
      }

      if (lines.every((l) => /^\s*\d+\.\s+/.test(l))) {
        const items = lines
          .map((l) => `<li>${formatInline(l.replace(/^\s*\d+\.\s+/, ''))}</li>`)
          .join('')
        return `<ol>${items}</ol>`
      }

      return `<p>${lines.map(formatInline).join('<br>')}</p>`
    })
    .join('')
}

function scrollToBottom() {
  nextTick(() => {
    if (messagesEl.value) {
      messagesEl.value.scrollTop = messagesEl.value.scrollHeight
    }
  })
}

async function fetchStats() {
  try {
    const res = await fetch(`${API_BASE}/api/stats`, { method: 'GET' })
    if (!res.ok) {
      backendOnline.value = false
      stats.value = null
      return
    }
    stats.value = (await res.json()) as StatsResponse
    backendOnline.value = true
  } catch {
    backendOnline.value = false
    stats.value = null
  }
}

function openChat() {
  isOpen.value = true
  fetchStats()
  scrollToBottom()
  nextTick(() => {
    inputEl.value?.focus()
  })
}

function toggleChat() {
  if (isOpen.value) {
    isOpen.value = false
  } else {
    openChat()
  }
}

function clearChat() {
  messages.value = []
  if (typeof window !== 'undefined') {
    window.sessionStorage.removeItem(STORAGE_KEY)
  }
  nextTick(() => inputEl.value?.focus())
}

function buildHistory(): ChatHistoryItem[] {
  return messages.value
    .filter((m) => !m.isError)
    .slice(-MAX_HISTORY_ITEMS)
    .map((m) => ({ role: m.role, content: m.content }))
}

async function sendQuestion(text?: string) {
  const question = (text ?? inputText.value).trim()
  if (!question || isLoading.value) return

  const history = buildHistory()

  messages.value.push({
    id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'user',
    content: question,
  })

  if (text === undefined) {
    inputText.value = ''
  }

  isLoading.value = true
  scrollToBottom()

  const payload: ChatRequest = { question, history }

  try {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })

    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const errBody = await res.json()
        if (typeof errBody?.detail === 'string') {
          detail = errBody.detail
        } else if (Array.isArray(errBody?.detail) && errBody.detail[0]?.msg) {
          detail = errBody.detail[0].msg
        }
      } catch {
        // ignore JSON parse error on non-JSON error bodies
      }
      throw new Error(`Ошибка сервера: ${detail}`)
    }

    const data = (await res.json()) as ChatResponse
    backendOnline.value = true

    messages.value.push({
      id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      role: 'assistant',
      content: data.answer,
      hasContext: data.has_context,
      sources: Array.isArray(data.sources) ? data.sources : [],
    })
  } catch (err) {
    const isNetworkError =
      err instanceof TypeError ||
      (err instanceof Error && /Failed to fetch|NetworkError/i.test(err.message))

    if (isNetworkError) {
      backendOnline.value = false
    }

    const message = isNetworkError
      ? `Сервер ассистента (${API_BASE}) недоступен. Убедитесь, что бэкенд запущен на порту 8000 и разрешает CORS.`
      : err instanceof Error
        ? err.message
        : 'Не удалось получить ответ от ассистента.'

    messages.value.push({
      id: `e-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      role: 'assistant',
      content: message,
      isError: true,
    })
  } finally {
    isLoading.value = false
    scrollToBottom()
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    sendQuestion()
  }
}

function handleGlobalKeydown(event: KeyboardEvent) {
  if (event.altKey && (event.key === 'a' || event.key === 'A' || event.key === 'ф' || event.key === 'Ф')) {
    event.preventDefault()
    toggleChat()
  } else if (event.key === 'Escape' && isOpen.value) {
    isOpen.value = false
  }
}

function navigateToSource(url: string) {
  const normalized = url.startsWith('/') ? url : `/${url}`
  router.go(normalized)
  if (typeof window !== 'undefined' && window.innerWidth < 768) {
    isOpen.value = false
  }
}

function formatScore(score?: number | null): string | null {
  if (typeof score !== 'number' || Number.isNaN(score)) return null
  return `${Math.round(score * 100)}%`
}

watch(
  messages,
  (val) => {
    if (typeof window === 'undefined') return
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(val))
    } catch {
      // ignore storage quota errors
    }
  },
  { deep: true },
)

onMounted(() => {
  if (typeof window !== 'undefined') {
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY)
      if (saved) {
        const parsed = JSON.parse(saved)
        if (Array.isArray(parsed)) {
          messages.value = parsed
        }
      }
    } catch {
      // ignore malformed storage
    }
    window.addEventListener('keydown', handleGlobalKeydown)
  }
})

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', handleGlobalKeydown)
  }
})
</script>

<template>
  <div class="rag-widget-root">
    <!-- Плавающая кнопка открытия чата -->
    <button
      type="button"
      class="rag-fab"
      :class="{ 'is-open': isOpen }"
      :aria-expanded="isOpen"
      aria-label="Открыть AI-ассистента по базе знаний"
      title="AI-ассистент (Alt+A)"
      @click="toggleChat"
    >
      <svg
        v-if="!isOpen"
        class="rag-fab-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        <path d="M8 9h8" />
        <path d="M8 13h5" />
      </svg>
      <svg
        v-else
        class="rag-fab-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M18 6 6 18" />
        <path d="m6 6 12 12" />
      </svg>
      <span class="rag-fab-label">{{ isOpen ? 'Скрыть' : 'Спросить базу' }}</span>
    </button>

    <!-- Окно чата -->
    <Transition name="rag-panel">
      <section
        v-if="isOpen"
        class="rag-panel"
        role="dialog"
        aria-label="AI-ассистент базы знаний"
      >
        <header class="rag-header">
          <div class="rag-header-info">
            <div class="rag-title-row">
              <span class="rag-title">AI-ассистент</span>
              <span
                class="rag-status-badge"
                :class="{
                  'is-online': backendOnline === true,
                  'is-offline': backendOnline === false,
                }"
                :title="`Endpoint: ${API_BASE}`"
              >
                <span class="rag-status-dot" />
                {{ statusLabel }}
              </span>
            </div>
            <p class="rag-subtitle">Отвечает по статьям базы знаний со ссылками</p>
          </div>

          <div class="rag-header-actions">
            <button
              type="button"
              class="rag-icon-btn"
              title="Обновить статус API"
              aria-label="Обновить статус API"
              @click="fetchStats"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
                <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                <polyline points="21 3 21 9 15 9" />
              </svg>
            </button>
            <button
              v-if="messages.length > 0"
              type="button"
              class="rag-icon-btn"
              title="Очистить историю"
              aria-label="Очистить историю"
              @click="clearChat"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
                <polyline points="3 6 5 6 21 6" />
                <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
                <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
              </svg>
            </button>
            <button
              type="button"
              class="rag-icon-btn"
              title="Закрыть (Esc)"
              aria-label="Закрыть окно чата"
              @click="isOpen = false"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
                <path d="M18 6 6 18" />
                <path d="m6 6 12 12" />
              </svg>
            </button>
          </div>
        </header>

        <div ref="messagesEl" class="rag-messages">
          <!-- Приветственный экран -->
          <div v-if="messages.length === 0" class="rag-empty">
            <p class="rag-empty-title">Задайте вопрос по материалам сайта</p>
            <p class="rag-empty-hint">
              Ассистент найдёт релевантные фрагменты в базе знаний и приложит ссылки на источники.
            </p>
            <div class="rag-chips">
              <button
                v-for="example in EXAMPLE_QUESTIONS"
                :key="example"
                type="button"
                class="rag-chip"
                :disabled="isLoading"
                @click="sendQuestion(example)"
              >
                {{ example }}
              </button>
            </div>
          </div>

          <!-- Лента сообщений -->
          <div
            v-for="msg in messages"
            :key="msg.id"
            class="rag-msg"
            :class="[
              `rag-msg--${msg.role}`,
              {
                'rag-msg--error': msg.isError,
                'rag-msg--no-context': msg.role === 'assistant' && msg.hasContext === false && !msg.isError,
              },
            ]"
          >
            <div v-if="msg.role === 'assistant' && msg.hasContext === false && !msg.isError" class="rag-notice">
              В базе знаний нет данных по вопросу
            </div>

            <div
              v-if="msg.role === 'assistant'"
              class="rag-bubble rag-markdown"
              v-html="renderMarkdown(msg.content)"
            />
            <div v-else class="rag-bubble">
              {{ msg.content }}
            </div>

            <!-- Карточки источников -->
            <div
              v-if="msg.role === 'assistant' && msg.sources && msg.sources.length > 0"
              class="rag-sources"
            >
              <div class="rag-sources-label">Источники</div>
              <a
                v-for="(src, idx) in msg.sources"
                :key="`${msg.id}-src-${idx}`"
                :href="src.url"
                class="rag-source-card"
                @click.prevent="navigateToSource(src.url)"
              >
                <div class="rag-source-main">
                  <span class="rag-source-title">{{ src.title }}</span>
                  <span v-if="src.section" class="rag-source-section">{{ src.section }}</span>
                </div>
                <span v-if="formatScore(src.score)" class="rag-source-score">
                  {{ formatScore(src.score) }}
                </span>
              </a>
            </div>
          </div>

          <!-- Индикатор генерации -->
          <div v-if="isLoading" class="rag-msg rag-msg--assistant">
            <div class="rag-bubble rag-loading">
              <span class="rag-dot" />
              <span class="rag-dot" />
              <span class="rag-dot" />
              <span class="rag-loading-text">Ищу в базе знаний…</span>
            </div>
          </div>
        </div>

        <!-- Поле ввода -->
        <form class="rag-input-bar" @submit.prevent="sendQuestion()">
          <textarea
            ref="inputEl"
            v-model="inputText"
            class="rag-textarea"
            rows="1"
            maxlength="2000"
            placeholder="Введите вопрос… (Enter — отправить)"
            :disabled="isLoading"
            @keydown="handleKeydown"
          />
          <button
            type="submit"
            class="rag-send-btn"
            :disabled="isLoading || !inputText.trim()"
            aria-label="Отправить вопрос"
            title="Отправить"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="18" height="18">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
          </button>
        </form>
      </section>
    </Transition>
  </div>
</template>

<style scoped>
.rag-widget-root {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 60;
  font-family: var(--vp-font-family-base);
}

.rag-fab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 46px;
  padding: 0 18px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #ffffff);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
  transition: transform 0.16s ease, background-color 0.16s ease, box-shadow 0.16s ease;
}

.rag-fab:hover {
  background: var(--vp-c-brand-2);
  transform: translateY(-1px);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.22);
}

.rag-fab.is-open {
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-1);
  border-color: var(--vp-c-divider);
}

.rag-fab-icon {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
}

.rag-panel {
  position: fixed;
  right: 20px;
  bottom: 78px;
  width: min(410px, calc(100vw - 32px));
  height: min(560px, calc(100vh - 110px));
  display: flex;
  flex-direction: column;
  border-radius: 16px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.22);
  overflow: hidden;
}

.rag-panel-enter-active,
.rag-panel-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.rag-panel-enter-from,
.rag-panel-leave-to {
  opacity: 0;
  transform: translateY(10px) scale(0.98);
}

.rag-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  padding: 14px 14px 12px 16px;
  border-bottom: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg-soft);
}

.rag-header-info {
  min-width: 0;
}

.rag-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.rag-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--vp-c-text-1);
}

.rag-subtitle {
  margin: 3px 0 0;
  font-size: 12px;
  color: var(--vp-c-text-2);
  line-height: 1.3;
}

.rag-status-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  background: var(--vp-c-default-soft);
  color: var(--vp-c-text-2);
}

.rag-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--vp-c-text-3);
}

.rag-status-badge.is-online {
  background: rgba(16, 185, 129, 0.14);
  color: #059669;
}

.dark .rag-status-badge.is-online {
  color: #34d399;
}

.rag-status-badge.is-online .rag-status-dot {
  background: #10b981;
}

.rag-status-badge.is-offline {
  background: rgba(239, 68, 68, 0.14);
  color: #dc2626;
}

.dark .rag-status-badge.is-offline {
  color: #f87171;
}

.rag-status-badge.is-offline .rag-status-dot {
  background: #ef4444;
}

.rag-header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.rag-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--vp-c-text-2);
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.rag-icon-btn:hover {
  background: var(--vp-c-default-soft);
  color: var(--vp-c-text-1);
}

.rag-messages {
  flex: 1;
  overflow-y: auto;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.rag-empty {
  margin: auto 0;
  text-align: center;
  padding: 12px 6px;
}

.rag-empty-title {
  margin: 0 0 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--vp-c-text-1);
}

.rag-empty-hint {
  margin: 0 0 14px;
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--vp-c-text-2);
}

.rag-chips {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.rag-chip {
  text-align: left;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-1);
  font-size: 12.5px;
  line-height: 1.35;
  cursor: pointer;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.rag-chip:hover:not(:disabled) {
  border-color: var(--vp-c-brand-1);
  background: var(--vp-c-brand-soft);
}

.rag-msg {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: 90%;
}

.rag-msg--user {
  align-self: flex-end;
}

.rag-msg--assistant {
  align-self: flex-start;
  width: 100%;
  max-width: 94%;
}

.rag-bubble {
  padding: 10px 13px;
  border-radius: 14px;
  font-size: 13.5px;
  line-height: 1.5;
  word-break: break-word;
}

.rag-msg--user .rag-bubble {
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #ffffff);
  border-bottom-right-radius: 4px;
}

.rag-msg--assistant .rag-bubble {
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-1);
  border: 1px solid var(--vp-c-divider);
  border-bottom-left-radius: 4px;
}

.rag-msg--no-context .rag-bubble {
  border-color: rgba(245, 158, 11, 0.45);
  background: rgba(245, 158, 11, 0.08);
}

.rag-msg--error .rag-bubble {
  border-color: rgba(239, 68, 68, 0.45);
  background: rgba(239, 68, 68, 0.08);
  color: #b91c1c;
}

.dark .rag-msg--error .rag-bubble {
  color: #fca5a5;
}

.rag-notice {
  align-self: flex-start;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}

.dark .rag-notice {
  color: #fbbf24;
}

.rag-markdown :deep(p) {
  margin: 0 0 8px;
}

.rag-markdown :deep(p:last-child) {
  margin-bottom: 0;
}

.rag-markdown :deep(ul),
.rag-markdown :deep(ol) {
  margin: 4px 0 8px;
  padding-left: 18px;
}

.rag-markdown :deep(ul:last-child),
.rag-markdown :deep(ol:last-child) {
  margin-bottom: 0;
}

.rag-markdown :deep(li) {
  margin: 2px 0;
}

.rag-markdown :deep(code) {
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--vp-c-default-soft);
}

.rag-sources {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 2px;
}

.rag-sources-label {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--vp-c-text-3);
  padding-left: 2px;
}

.rag-source-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg);
  text-decoration: none;
  color: inherit;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.rag-source-card:hover {
  border-color: var(--vp-c-brand-1);
  background: var(--vp-c-brand-soft);
}

.rag-source-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.rag-source-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--vp-c-brand-1);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rag-source-section {
  font-size: 11.5px;
  color: var(--vp-c-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rag-source-score {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 6px;
  background: var(--vp-c-default-soft);
  color: var(--vp-c-text-2);
}

.rag-loading {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.rag-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--vp-c-brand-1);
  animation: rag-bounce 1.2s infinite ease-in-out;
}

.rag-dot:nth-child(2) {
  animation-delay: 0.2s;
}

.rag-dot:nth-child(3) {
  animation-delay: 0.4s;
}

.rag-loading-text {
  margin-left: 4px;
  font-size: 12.5px;
  color: var(--vp-c-text-2);
}

@keyframes rag-bounce {
  0%, 80%, 100% {
    opacity: 0.3;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.rag-input-bar {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px;
  border-top: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg-soft);
}

.rag-textarea {
  flex: 1;
  resize: none;
  min-height: 38px;
  max-height: 110px;
  padding: 8px 11px;
  border-radius: 10px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.4;
  outline: none;
}

.rag-textarea:focus {
  border-color: var(--vp-c-brand-1);
}

.rag-send-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border: none;
  border-radius: 10px;
  background: var(--vp-c-brand-1);
  color: var(--vp-button-brand-text, #ffffff);
  cursor: pointer;
  transition: background-color 0.14s ease, opacity 0.14s ease;
}

.rag-send-btn:hover:not(:disabled) {
  background: var(--vp-c-brand-2);
}

.rag-send-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

@media (max-width: 640px) {
  .rag-widget-root {
    right: 12px;
    bottom: 12px;
  }

  .rag-panel {
    right: 12px;
    bottom: 68px;
    width: calc(100vw - 24px);
    height: min(75vh, 520px);
  }
}
</style>
