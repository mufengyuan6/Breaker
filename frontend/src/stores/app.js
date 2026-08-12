import { create } from 'zustand'

export const useAppStore = create((set, get) => ({
  // ===== State =====
  productionQueue: [],
  reviewDataCount: 0,
  currentScreen: 0,
  isDark: false,
  isLoading: false,
  trustLevel: 'L1', // L1 / L2 / L3

  // ===== Computed =====
  get canAutoPublish() {
    return get().trustLevel === 'L3'
  },
  get canAutoSchedule() {
    return ['L2', 'L3'].includes(get().trustLevel)
  },

  // ===== Actions =====
  addToProductionQueue(item) {
    set((s) => ({ productionQueue: [...s.productionQueue, item] }))
  },

  removeFromProductionQueue(topicId) {
    set((s) => ({
      productionQueue: s.productionQueue.filter((item) => item.topic_id !== topicId),
    }))
  },

  setReviewDataCount(count) {
    set({ reviewDataCount: count })
  },

  setCurrentScreen(index) {
    set({ currentScreen: index })
  },

  toggleDark() {
    set((s) => {
      const isDark = !s.isDark
      document.documentElement.classList.toggle('dark', isDark)
      return { isDark }
    })
  },

  setTrustLevel(level) {
    if (['L1', 'L2', 'L3'].includes(level)) {
      set({ trustLevel: level })
    }
  },

  setLoading(val) {
    set({ isLoading: val })
  },

  $reset() {
    set({
      productionQueue: [],
      reviewDataCount: 0,
      currentScreen: 0,
      isDark: false,
      isLoading: false,
      trustLevel: 'L1',
    })
  },
}))
