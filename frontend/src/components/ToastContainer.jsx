import BreakerIcon from './BreakerIcon.jsx'
import { useToastStore } from '@/hooks/useToast'

function toastClass(type) {
  const map = {
    success: 'bg-green-50 border-l-4 border-success',
    error: 'bg-red-50 border-l-4 border-error',
    warning: 'bg-amber-50 border-l-4 border-warning',
    info: 'bg-blue-50 border-l-4 border-brand',
  }
  return map[type] || map.info
}

function toastTextClass(type) {
  const map = {
    success: 'text-success',
    error: 'text-error',
    warning: 'text-warning',
    info: 'text-brand',
  }
  return map[type] || map.info
}

export default function ToastContainer() {
  const toasts = useToastStore((s) => s.toasts)
  const remove = useToastStore((s) => s.remove)

  return (
    <div className="fixed top-0 right-0 z-50 flex flex-col gap-2 p-4 max-w-sm">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={`rounded-lg shadow-lg p-4 flex items-start gap-3 ${toastClass(toast.type)}`}
        >
          <span className={`text-sm flex-1 ${toastTextClass(toast.type)}`}>{toast.message}</span>
          {toast.action && (
            <button
              className={`text-xs font-medium underline ${toastTextClass(toast.type)}`}
              onClick={toast.action.handler}
            >
              {toast.action.label}
            </button>
          )}
          <button className="text-text-tertiary hover:text-text-primary text-sm" onClick={() => remove(toast.id)}>
            <BreakerIcon name="x" size="xs" />
          </button>
        </div>
      ))}
    </div>
  )
}
