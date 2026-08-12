import { create } from 'zustand'
import { productionsApi } from '@/api/productions'

export const useQueueStore = create((set, get) => ({
  // ===== State =====
  productionQueue: [],
  activeProductions: [],
  completedProductions: [],

  // ===== Computed =====
  get hasActiveProductions() {
    return get().activeProductions.length > 0
  },
  get queueLength() {
    return get().productionQueue.length
  },

  // ===== Actions =====
  addToQueue(item) {
    set((s) => ({
      productionQueue: [
        ...s.productionQueue,
        {
          ...item,
          status: 'queued',
          progress: 0,
          addedAt: Date.now(),
        },
      ],
    }))
  },

  startProduction(productionId) {
    set((s) => {
      const item = s.productionQueue.find((p) => p.id === productionId)
      if (!item) return s
      const active = { ...item, status: 'producing', progress: 0 }
      return {
        productionQueue: s.productionQueue.filter((p) => p.id !== productionId),
        activeProductions: [...s.activeProductions, active],
      }
    })
  },

  /** @param {string} productionId @param {number|string} progressOrPhase 兼容 (id, progress, phase) 与 (id, phase, progress) */
  updateProgress(productionId, progressOrPhase, phaseOrProgress) {
    set((s) => {
      const idx = s.activeProductions.findIndex((p) => p.id === productionId)
      if (idx === -1) return s
      const item = { ...s.activeProductions[idx] }
      // Screen2 WS: (id, phase, progress)；本地 pipeline 也曾用此顺序
      if (typeof progressOrPhase === 'string' || (typeof phaseOrProgress === 'number' && typeof progressOrPhase !== 'number')) {
        item.phase = progressOrPhase || item.phase
        if (typeof phaseOrProgress === 'number') item.progress = phaseOrProgress
      } else {
        item.progress = typeof progressOrPhase === 'number' ? progressOrPhase : item.progress
        item.phase = phaseOrProgress || item.phase
      }
      const activeProductions = [...s.activeProductions]
      activeProductions[idx] = item
      return { activeProductions }
    })
  },

  completeProduction(productionId, result) {
    set((s) => {
      const idx = s.activeProductions.findIndex((p) => p.id === productionId)
      if (idx === -1) return s
      const item = {
        ...s.activeProductions[idx],
        status: 'completed',
        progress: 100,
        result,
      }
      return {
        activeProductions: s.activeProductions.filter((p) => p.id !== productionId),
        completedProductions: [...s.completedProductions, item],
      }
    })
  },

  failProduction(productionId, error) {
    set((s) => {
      const idx = s.activeProductions.findIndex((p) => p.id === productionId)
      if (idx === -1) return s
      const item = { ...s.activeProductions[idx], status: 'failed', error }
      const activeProductions = [...s.activeProductions]
      activeProductions[idx] = item
      return { activeProductions }
    })
  },

  async fetchProductions() {
    try {
      const data = await productionsApi.getProductions()
      const normalize = (p) => {
        const raw = p.raw_status || p.status || 'queued'
        const status = ['producing', 'approved', 'active'].includes(raw)
          ? 'active'
          : (p.status || raw)
        return {
          ...p,
          id: p.id || p.production_id,
          content_type: p.content_type || p.format || 'video',
          format: p.format || p.content_type || 'video',
          status,
          raw_status: raw,
          progress: p.progress ?? 0,
          handover: p.handover || 'draft_pending',
          timeline_clips: p.timeline_clips || [],
        }
      }
      set({
        activeProductions: (data.active || []).map(normalize),
        completedProductions: (data.completed || []).map(normalize),
        // 后端 queue 字段 → 前端 productionQueue（含 content_type）
        productionQueue: (data.queue || []).map(normalize),
      })
    } catch (e) {
      console.error('Failed to fetch productions:', e)
    }
  },

  $reset() {
    set({ productionQueue: [], activeProductions: [], completedProductions: [] })
  },
}))
