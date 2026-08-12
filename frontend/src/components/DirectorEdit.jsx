import { useState, useRef, useEffect, useImperativeHandle, forwardRef } from 'react'

// DirectorEdit — 视频对话式修改面板（"把第30秒换成海浪"→定位→局部重生成）
const QUICK_COMMANDS = [
  { label: '替换片段', template: '把第__秒换成__' },
  { label: '加快节奏', template: '这段节奏加快' },
  { label: '调整色调', template: '把色调调暖一点' },
  { label: '加转场', template: '在第__和__之间加一个过渡' },
  { label: '改配乐', template: '换一个更__的BGM' },
]

const TYPE_LABELS = { replace: '替换', insert: '插入', delete: '删除', adjust: '调整' }

const TYPE_BADGE_CLASSES = {
  replace: 'bg-blue-100 dark:bg-blue-900/20 text-blue-600',
  insert: 'bg-green-100 dark:bg-green-900/20 text-green-600',
  delete: 'bg-red-100 dark:bg-red-900/20 text-red-600',
  adjust: 'bg-purple-100 dark:bg-purple-900/20 text-purple-600',
}

const DirectorEdit = forwardRef(function DirectorEdit(
  { editHistory = [], thinking = false, onSend, onUndo, onConfirmEdit, onRejectEdit },
  ref
) {
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState([])
  const historyRef = useRef(null)

  const confirmedCount = editHistory.filter((e) => e.confirmed).length
  const pendingCount = editHistory.filter((e) => !e.confirmed && !e.rejected).length

  function typeLabel(type) {
    return TYPE_LABELS[type] || type
  }

  function typeBadgeClass(type) {
    return TYPE_BADGE_CLASSES[type] || 'bg-gray-100 text-text-secondary'
  }

  // Auto-scroll
  useEffect(() => {
    if (historyRef.current) {
      historyRef.current.scrollTop = historyRef.current.scrollHeight
    }
  }, [editHistory.length, messages.length])

  useImperativeHandle(ref, () => ({
    addAiMessage: (text) => setMessages((prev) => [...prev, { role: 'ai', text }]),
    clear: () => {
      setMessages([])
      setInput('')
    },
  }))

  function send() {
    const text = input.trim()
    if (!text || thinking) return
    setMessages((prev) => [...prev, { role: 'user', text }])
    setInput('')
    onSend?.({ instruction: text })
  }

  function sendCommand(template) {
    setInput(template)
  }

  return (
    <div className="director-edit bg-white dark:bg-gray-800 rounded-2xl shadow-sm border border-gray-100 dark:border-gray-700 flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100 dark:border-gray-700">
        <div className="flex items-center gap-2">
          <span className="text-sm">🎬</span>
          <h3 className="text-sm font-bold text-text-primary">Director 编辑</h3>
          {confirmedCount > 0 && (
            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-green-100 dark:bg-green-900/20 text-green-600">
              {confirmedCount} 已确认
            </span>
          )}
          {pendingCount > 0 && (
            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-amber-100 dark:bg-amber-900/20 text-amber-600">
              {pendingCount} 待确认
            </span>
          )}
        </div>
        <button
          className="text-[10px] px-2 py-1 rounded-lg border border-gray-200 dark:border-gray-600 text-text-secondary hover:text-brand transition-colors"
          disabled={editHistory.length === 0}
          onClick={onUndo}
        >
          ↩ 撤销
        </button>
      </div>

      {/* Quick command chips */}
      <div className="px-4 py-2 flex flex-wrap gap-1.5 border-b border-gray-50 dark:border-gray-800/50">
        {QUICK_COMMANDS.map((cmd) => (
          <button
            key={cmd.label}
            className="text-[10px] px-2 py-1 rounded-full bg-gray-100 dark:bg-gray-700 text-text-secondary hover:bg-brand/10 hover:text-brand transition-colors"
            onClick={() => sendCommand(cmd.template)}
          >
            {cmd.label}
          </button>
        ))}
      </div>

      {/* Edit history list */}
      <div className="flex-1 overflow-y-auto px-4 py-2 space-y-2" ref={historyRef}>
        {/* Welcome */}
        {editHistory.length === 0 && messages.length === 0 && (
          <div className="text-center py-8">
            <p className="text-2xl mb-1">✂️</p>
            <p className="text-xs text-text-secondary">告诉我你想要的修改</p>
            <p className="text-[10px] text-text-tertiary mt-1">例："把第30秒换成海浪画面"</p>
          </div>
        )}

        {/* Chat messages */}
        {messages.map((msg, i) => (
          <div key={`msg-${i}`} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`max-w-[85%] rounded-xl px-3 py-2 text-xs ${
                msg.role === 'user'
                  ? 'bg-brand text-white rounded-br-md'
                  : 'bg-gray-100 dark:bg-gray-700 text-text-primary rounded-bl-md'
              }`}
            >
              {msg.text}
            </div>
          </div>
        ))}

        {/* Edit history items */}
        {editHistory.map((edit, i) => (
          <div
            key={edit.editId || i}
            className={`rounded-xl border p-2.5 text-xs ${
              edit.confirmed
                ? 'border-green-200 dark:border-green-800 bg-green-50 dark:bg-green-900/10'
                : edit.rejected
                  ? 'border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/10'
                  : 'border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/10'
            }`}
          >
            {/* Edit summary */}
            <div className="flex items-start justify-between mb-1.5">
              <div className="flex items-center gap-1.5">
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${typeBadgeClass(edit.type)}`}>
                  {typeLabel(edit.type)}
                </span>
                <span className="text-[10px] text-text-tertiary font-mono">片段 #{edit.clipIndex ?? '-'}</span>
              </div>
              {/* Confirm/Reject/Undo buttons (only for unconfirmed items) */}
              {!edit.confirmed && !edit.rejected ? (
                <div className="flex gap-1">
                  <button
                    className="w-6 h-6 rounded-lg flex items-center justify-center text-[10px] bg-green-500/10 text-green-600 hover:bg-green-500/20 transition-colors"
                    title="确认"
                    onClick={() => onConfirmEdit?.(edit)}
                  >
                    ✓
                  </button>
                  <button
                    className="w-6 h-6 rounded-lg flex items-center justify-center text-[10px] bg-red-500/10 text-red-500 hover:bg-red-500/20 transition-colors"
                    title="拒绝"
                    onClick={() => onRejectEdit?.(edit)}
                  >
                    ✗
                  </button>
                </div>
              ) : (
                <span className={`text-[10px] font-medium ${edit.confirmed ? 'text-green-600' : 'text-red-500'}`}>
                  {edit.confirmed ? '已确认' : '已拒绝'}
                </span>
              )}
            </div>

            {/* Diff preview */}
            {edit.old !== undefined && (
              <div className="grid grid-cols-2 gap-2 mt-1.5">
                <div className="bg-white dark:bg-gray-800 rounded-lg p-1.5">
                  <span className="text-[9px] text-text-tertiary block mb-0.5">原文</span>
                  <span className="text-[10px] text-red-500 line-through line-clamp-2">{edit.old}</span>
                </div>
                <div className="bg-white dark:bg-gray-800 rounded-lg p-1.5">
                  <span className="text-[9px] text-text-tertiary block mb-0.5">新稿</span>
                  <span className="text-[10px] text-green-600 font-medium line-clamp-2">{edit.new}</span>
                </div>
              </div>
            )}

            {/* User instruction */}
            <div className="mt-1.5 text-[10px] text-text-tertiary">
              <span className="text-text-secondary">指令:</span> "{edit.instruction}"
            </div>
          </div>
        ))}

        {/* Thinking indicator */}
        {thinking && (
          <div className="flex justify-start">
            <div className="flex items-center gap-1 px-3 py-2 rounded-2xl bg-gray-100 dark:bg-gray-700">
              <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce" style={{ animationDelay: '0ms' }}></span>
              <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce" style={{ animationDelay: '150ms' }}></span>
              <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce" style={{ animationDelay: '300ms' }}></span>
            </div>
          </div>
        )}
      </div>

      {/* Input area */}
      <div className="px-4 py-3 border-t border-gray-100 dark:border-gray-700">
        <div className="flex items-center gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyUp={(e) => e.key === 'Enter' && send()}
            className="flex-1 px-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-700 text-sm text-text-primary outline-none border border-transparent focus:border-brand/30 transition-colors"
            placeholder="输入修改指令... 例：把第30秒换成海浪"
          />
          <button
            className="w-9 h-9 flex-shrink-0 rounded-full bg-brand text-white text-sm flex items-center justify-center hover:brightness-110 transition-colors disabled:opacity-40"
            disabled={!input.trim() || thinking}
            onClick={send}
          >
            →
          </button>
        </div>
      </div>
    </div>
  )
})

export default DirectorEdit
