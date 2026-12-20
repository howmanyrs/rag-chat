export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatRequest {
  question: string
  history?: ChatHistoryItem[]
}

export interface SourceItem {
  title: string
  url: string
  section?: string | null
  score?: number | null
}

export interface ChatResponse {
  answer: string
  has_context: boolean
  sources: SourceItem[]
}

export interface ReindexResponse {
  status: 'ok'
  updated_files: number
  total_articles: number
  total_chunks: number
}

export interface StatsResponse {
  status: 'ok' | 'indexing' | 'error'
  backend: 'mock' | 'rag'
  total_articles: number
  total_chunks: number
  last_indexed_at?: string | null
}
