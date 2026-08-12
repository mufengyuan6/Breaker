import { create } from 'zustand'

export const useStyleConfigStore = create((set, get) => ({
  // ===== State =====
  videoStyle: '',         // 简约信息流 / 丰富动感
  renderEngine: '',       // remotion / vimax / hybrid
  templateName: '',
  durationRange: { min: 15, max: 30 },
  isOverseas: false,
  targetPlatform: 'xiaohongshu',

  // ===== Computed =====
  get isRemotion() {
    return get().renderEngine === 'remotion'
  },
  get isVimax() {
    return get().renderEngine === 'vimax'
  },
  get isHybrid() {
    return get().renderEngine === 'hybrid'
  },
  get availableStyles() {
    const s = get()
    if (s.isOverseas) {
      return [
        { value: '简约信息流', label: 'Minimal Info', engine: 'remotion' },
        { value: '丰富动感', label: 'Dynamic Visual', engine: 'vimax' },
      ]
    }
    return [
      { value: '简约信息流', label: '简约信息流', engine: 'remotion' },
      { value: '丰富动感', label: '丰富动感', engine: 'vimax' },
    ]
  },

  // ===== Actions =====
  setVideoStyle(style) {
    set({ videoStyle: style })
    const match = get().availableStyles.find((s) => s.value === style)
    if (match) {
      set({ renderEngine: match.engine })
    }
  },

  setRenderEngine(engine) {
    set({ renderEngine: engine })
  },

  setTemplate(name) {
    set({ templateName: name })
  },

  setDurationRange(min, max) {
    set({ durationRange: { min, max } })
  },

  setOverseas(val) {
    set({ isOverseas: val })
  },

  setTargetPlatform(platform) {
    set({ targetPlatform: platform })
  },

  $reset() {
    set({
      videoStyle: '',
      renderEngine: '',
      templateName: '',
      durationRange: { min: 15, max: 30 },
      isOverseas: false,
      targetPlatform: 'xiaohongshu',
    })
  },
}))
