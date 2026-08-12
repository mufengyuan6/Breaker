import { create } from 'zustand'

const STORAGE_KEY = 'breaker_favorites'

function readFavorites() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    const list = raw ? JSON.parse(raw) : []
    if (!Array.isArray(list)) return []
    // 归一化：保证每个收藏项都有稳定 key，避免 keyed 列表报错
    return list.map((f, i) => ({
      ...f,
      topic_id: f.topic_id ?? f.id ?? `fav_${i}_${Date.now()}`,
    }))
  } catch {
    return []
  }
}

function writeFavorites(favs) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(favs))
  } catch {
    // localStorage 满了，忽略
  }
}

export const useFavoritesStore = create((set, get) => ({
  // ===== State =====
  favorites: readFavorites(),
  filterCategory: 'all',        // 'all' | category key
  sortKey: 'added',             // 'added' | 'score' | 'likes' | 'comments' | 'shares' | 'total'
  sortDir: 'desc',              // 'asc' | 'desc'

  // ===== Computed =====
  get categories() {
    const cats = new Set()
    get().favorites.forEach((f) => {
      if (f.category) cats.add(f.category)
    })
    return Array.from(cats)
  },

  get filteredFavorites() {
    const s = get()
    let list = [...s.favorites]
    // 分类筛选
    if (s.filterCategory !== 'all') {
      list = list.filter((f) => f.category === s.filterCategory)
    }
    // 排序
    list.sort((a, b) => {
      let va, vb
      switch (s.sortKey) {
        case 'score':
          va = a.score || 0; vb = b.score || 0; break
        case 'likes':
          va = a.metrics?.likes || 0; vb = b.metrics?.likes || 0; break
        case 'comments':
          va = a.metrics?.comments || 0; vb = b.metrics?.comments || 0; break
        case 'shares':
          va = a.metrics?.shares || 0; vb = b.metrics?.shares || 0; break
        case 'total':
          va = a.metrics?.total || 0; vb = b.metrics?.total || 0; break
        case 'added':
        default:
          va = a._addedAt || 0; vb = b._addedAt || 0; break
      }
      return s.sortDir === 'desc' ? vb - va : va - vb
    })
    return list
  },

  get favCount() {
    return get().favorites.length
  },

  // ===== Actions =====
  isFavorited(topicId) {
    return get().favorites.some((f) => f.topic_id === topicId)
  },

  addFavorite(topic) {
    if (get().isFavorited(topic.topic_id)) return false
    const favorites = [
      ...get().favorites,
      { ...topic, _addedAt: Date.now() },
    ]
    set({ favorites })
    writeFavorites(favorites)
    return true
  },

  removeFavorite(topicId) {
    const favorites = get().favorites.filter((f) => f.topic_id !== topicId)
    if (favorites.length === get().favorites.length) return false
    set({ favorites })
    writeFavorites(favorites)
    return true
  },

  toggleFavorite(topic) {
    if (get().isFavorited(topic.topic_id)) {
      get().removeFavorite(topic.topic_id)
      return false
    } else {
      get().addFavorite(topic)
      return true
    }
  },

  reorder(fromIndex, toIndex) {
    const favorites = [...get().favorites]
    if (fromIndex < 0 || fromIndex >= favorites.length) return
    if (toIndex < 0 || toIndex >= favorites.length) return
    const [item] = favorites.splice(fromIndex, 1)
    favorites.splice(toIndex, 0, item)
    set({ favorites })
    writeFavorites(favorites)
  },

  setFilter(cat) {
    set({ filterCategory: cat })
  },

  setSort(key, dir) {
    set((s) => ({ sortKey: key, ...(dir ? { sortDir: dir } : {}) }))
  },

  clearAll() {
    set({ favorites: [] })
    writeFavorites([])
  },

  // 显式持久化方法（供 Screen5 等组件直接调用）
  loadFromLocal() {
    set({ favorites: readFavorites() })
  },
  saveToLocalStore() {
    writeFavorites(get().favorites)
  },
}))
