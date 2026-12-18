<script setup lang="ts">
/**
 * Список разделов базы знаний для главной страницы.
 * Строится автоматически из `themeConfig.sidebar` в config.mts:
 * добавили раздел или статью в сайдбар — она появится и здесь.
 */
import { computed } from 'vue'
import { useData, withBase } from 'vitepress'

interface SidebarItem {
  text?: string
  link?: string
  items?: SidebarItem[]
}

const { theme } = useData()

const sections = computed(() => {
  const sidebar = theme.value.sidebar
  const groups: SidebarItem[] = Array.isArray(sidebar)
    ? sidebar
    : Object.values(sidebar ?? {}).flat() as SidebarItem[]

  return groups
    .filter((g) => g.items?.length)
    .map((g) => ({
      title: g.text ?? '',
      articles: g.items!.filter((i) => i.link) as Required<Pick<SidebarItem, 'text' | 'link'>>[]
    }))
})

function plural(n: number) {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return 'статья'
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'статьи'
  return 'статей'
}
</script>

<template>
  <section class="domain-grid">
    <h2 class="dg-title">Разделы</h2>
    <div class="dg-list">
      <div v-for="s in sections" :key="s.title" class="dg-section">
        <a class="dg-head" :href="withBase(s.articles[0].link)">
          <span class="dg-name">{{ s.title }}</span>
          <span class="dg-count">{{ s.articles.length }} {{ plural(s.articles.length) }}</span>
        </a>
        <ul class="dg-articles">
          <li v-for="a in s.articles" :key="a.link">
            <a :href="withBase(a.link)">{{ a.text }}</a>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<style scoped>
.domain-grid {
  padding: 8px 0 96px;
}

.dg-title {
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--vp-c-text-3);
  margin: 0 0 12px;
}

.dg-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr));
  column-gap: 48px;
}

.dg-section {
  border-top: 1px solid var(--vp-c-divider);
  padding: 16px 0 20px;
}

.dg-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
  color: var(--vp-c-text-1);
  text-decoration: none;
}

.dg-name {
  font-size: 17px;
  font-weight: 600;
}

.dg-head:hover .dg-name {
  color: var(--vp-c-brand-1);
}

.dg-count {
  font-size: 13px;
  color: var(--vp-c-text-3);
  white-space: nowrap;
}

.dg-articles {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
}

.dg-articles li {
  margin: 4px 0;
}

.dg-articles a {
  font-size: 14px;
  color: var(--vp-c-text-2);
  text-decoration: none;
}

.dg-articles a:hover {
  color: var(--vp-c-brand-1);
}

</style>
