import { useEffect, useRef, useState } from 'react'

// PenetrationTip — 全局记忆渗透提示气泡
const STATE_ICONS = { recommend: '💡', warning: '⚠️', info: 'ℹ️' }
const STATE_CLASSES = {
  recommend: 'bg-accent/95 text-white',
  warning: 'bg-amber-500/95 text-white',
  info: 'bg-gray-800/95 dark:bg-gray-700/95 text-white',
}

export default function PenetrationTip({
  data = null,              // { content, reason, options, state, type }
  visible = false,
  position = 'bottom',      // 'bottom' | 'top' | 'inline'
  autoDismiss = 12000,      // ms, 0 = no auto dismiss
  onAction,
  onDismiss,
}) {
  const [_visible, setVisible] = useState(false)
  const dismissTimerRef = useRef(null)

  useEffect(() => {
    setVisible(visible)
    if (visible && autoDismiss > 0) {
      clearTimeout(dismissTimerRef.current)
      dismissTimerRef.current = setTimeout(() => dismiss(), autoDismiss)
    }
    return () => clearTimeout(dismissTimerRef.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, autoDismiss])

  const positionClass = {
    bottom: 'bottom-20 left-0 right-0 px-4',
    top: 'top-20 left-0 right-0 px-4',
    inline: '',
  }[position] || 'bottom-20 left-0 right-0 px-4'

  const stateIcon = STATE_ICONS[data?.state] || '💡'
  const stateClass = STATE_CLASSES[data?.state] || STATE_CLASSES.info

  function optionClass(action) {
    return action === 'adopt' || action === 'accept'
      ? 'bg-white/20 hover:bg-white/30 text-white'
      : 'bg-black/10 hover:bg-black/20 text-white/90'
  }

  function handle(opt) {
    onAction?.(opt)
    dismiss()
  }

  function dismiss() {
    setVisible(false)
    clearTimeout(dismissTimerRef.current)
    onDismiss?.()
  }

  if (!_visible || !data) return null

  return (
    <div
      className={`penetration-tip z-30 ${positionClass} ${position === 'inline' ? 'relative mb-4 pointer-events-auto' : 'fixed pointer-events-none'}`}
    >
      <div className={`pointer-events-auto max-w-xs mx-auto rounded-2xl shadow-lg p-3 ${stateClass}`}>
        <div className="flex items-start gap-2.5">
          {/* Icon */}
          <span className="text-lg flex-shrink-0 mt-0.5">{stateIcon}</span>

          {/* Content */}
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium leading-relaxed">{data.content}</p>
            {data.reason && <p className="text-[10px] opacity-70 mt-0.5">{data.reason}</p>}

            {/* Options */}
            {data.options?.length > 0 && (
              <div className="flex gap-1.5 mt-2">
                {data.options.slice(0, 3).map((opt) => (
                  <button
                    key={opt.action}
                    className={`text-[10px] px-2.5 py-1 rounded-xl font-medium transition-colors whitespace-nowrap ${optionClass(opt.action)}`}
                    onClick={() => handle(opt)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Close */}
          <button
            className="w-6 h-6 flex-shrink-0 rounded-full flex items-center justify-center text-[10px] opacity-50 hover:opacity-100 transition-opacity mt-0.5"
            onClick={dismiss}
          >✕</button>
        </div>
      </div>
    </div>
  )
}
