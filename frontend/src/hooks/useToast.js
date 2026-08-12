import { create } from 'zustand'

let nextId = 0

export const useToastStore = create((set, get) => ({
  toasts: [],

  add(message, type = 'info', options = {}) {
    const id = nextId++
    const toast = {
      id,
      message,
      type,
      action: options.action || null,
      duration: options.duration ?? 4000,
    }
    set((s) => ({ toasts: [...s.toasts, toast] }))

    if (toast.duration > 0) {
      setTimeout(() => get().remove(id), toast.duration)
    }
    return id
  },

  remove(id) {
    set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }))
  },

  success(message, options) {
    return get().add(message, 'success', options)
  },

  error(message, options) {
    return get().add(message, 'error', { duration: 6000, ...options })
  },

  warning(message, options) {
    return get().add(message, 'warning', options)
  },

  info(message, options) {
    return get().add(message, 'info', options)
  },
}))

/** 组件内使用：const { success, error } = useToast() */
export function useToast() {
  const s = useToastStore()
  return {
    success: s.success,
    error: s.error,
    warning: s.warning,
    info: s.info,
    add: s.add,
    remove: s.remove,
  }
}

export default useToastStore
