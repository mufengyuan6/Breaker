import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'

// AIEditorFloat — AI 编辑浮窗（文案类）：选中文本→浮窗弹出→4快捷操作→SSE串流→点击替换
const STYLE_OPTIONS = [
  { value: 'colloquial', label: '口语化' },
  { value: 'professional', label: '专业感' },
  { value: 'grassplanting', label: '种草风' },
  { value: 'tutorial', label: '教程感' },
  { value: 'emotional', label: '情感共鸣' },
]

const STYLE_LABELS = {
  colloquial: '口语化', professional: '专业感', grassplanting: '种草风',
  tutorial: '教程感', emotional: '情感共鸣',
}

export default function AIEditorFloat({
  visible = false,
  selectedText = '',
  position = { x: 0, y: 0 }, // from selection rect
  preferredStyle = '', // from ProfileEngine
  onClose,
  onAction,
  onApply,
}) {
  const [floatX, setFloatX] = useState(0)
  const [floatY, setFloatY] = useState(0)
  const [activeStyle, setActiveStyle] = useState('')
  const [showStylePicker, setShowStylePicker] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const [streamResult, setStreamResult] = useState('')
  const timerRef = useRef(null)

  // Position calculation + preferredStyle sync
  useEffect(() => {
    if (visible) {
      setFloatX(Math.min(position.x, window.innerWidth - 340))
      setFloatY(Math.min(position.y + 20, window.innerHeight - 480))
    }
    if (preferredStyle) setActiveStyle(preferredStyle)
  }, [position, visible, preferredStyle])

  // Cleanup timer on unmount
  useEffect(() => () => clearInterval(timerRef.current), [])

  function selectStyle(val) {
    setActiveStyle(val)
    setShowStylePicker(false)
  }

  function doAction(action) {
    setStreaming(true)
    setStreamResult('')
    onAction?.({
      action,
      style: activeStyle || 'colloquial',
      text: selectedText,
    })

    // Simulate SSE streaming (parent should provide this via SSE)
    simulateStream(action)
  }

  function simulateStream(action) {
    // Demo - parent should replace this with real SSE
    const texts = {
      polish: '这段文字经过AI润色后，表达更加流畅自然，语气更加贴近目标受众...',
      expand: '原文核心观点在此得到扩写，增加了具体的案例和数据支撑，使论证更加充分有力，同时也保留了原有的风格基调...',
      shorten: '精简后的核心要点：1) ... 2) ... 3) ...',
      style: `已将风格调整为${STYLE_LABELS[activeStyle] || activeStyle}风格表述...`,
    }
    const base = texts[action] || texts.polish
    const chars = base.split('')
    let i = 0
    clearInterval(timerRef.current)
    timerRef.current = setInterval(() => {
      if (i < chars.length) {
        setStreamResult((prev) => prev + chars[i++])
      } else {
        clearInterval(timerRef.current)
        setStreaming(false)
      }
    }, 30)
  }

  function applyResult() {
    onApply?.({
      original: selectedText,
      result: streamResult,
      style: activeStyle,
    })
    onClose?.()
  }

  function reset() {
    setStreamResult('')
    setStreaming(false)
  }

  if (!visible) return null

  return createPortal(
    <div className="ai-editor-float fixed z-50">
      {/* 浮窗容器（跟随选中文本位置） */}
      <div
        className="absolute rounded-2xl shadow-xl border border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 w-80 pointer-events-auto"
        style={{ top: `${floatY}px`, left: `${floatX}px` }}
      >
        {/* Header */}
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <span className="text-sm">✏️</span>
            <h3 className="text-xs font-bold text-text-primary">AI 编辑</h3>
          </div>
          <button
            className="w-6 h-6 rounded-full flex items-center justify-center text-text-tertiary hover:text-text-primary transition-colors"
            onClick={onClose}
          >
            &times;
          </button>
        </div>

        {/* 选中文本预览 */}
        <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5 mb-3">
          <span className="text-[10px] text-text-tertiary block mb-0.5">选中文本</span>
          <p className="text-xs text-text-primary line-clamp-3">{selectedText}</p>
        </div>

        {/* 4 快捷操作按钮 */}
        <div className="grid grid-cols-2 gap-2 mb-3">
          <button
            className="py-2 rounded-xl text-xs font-medium transition-colors bg-gray-50 dark:bg-gray-700 text-text-secondary hover:bg-brand/10 hover:text-brand"
            disabled={streaming}
            onClick={() => doAction('polish')}
          >
            ✨ 润色
          </button>
          <button
            className="py-2 rounded-xl text-xs font-medium transition-colors bg-gray-50 dark:bg-gray-700 text-text-secondary hover:bg-brand/10 hover:text-brand"
            disabled={streaming}
            onClick={() => doAction('expand')}
          >
            📝 扩写
          </button>
          <button
            className="py-2 rounded-xl text-xs font-medium transition-colors bg-gray-50 dark:bg-gray-700 text-text-secondary hover:bg-brand/10 hover:text-brand"
            disabled={streaming}
            onClick={() => doAction('shorten')}
          >
            ✂️ 缩写
          </button>
          <button
            className="py-2 rounded-xl text-xs font-medium transition-colors bg-gray-50 dark:bg-gray-700 text-text-secondary hover:text-purple-500"
            disabled={streaming}
            onClick={() => setShowStylePicker((v) => !v)}
          >
            🎨 换风格 <span className="text-[10px] opacity-70">({activeStyle ? STYLE_LABELS[activeStyle] || activeStyle : '默认'})</span>
          </button>
        </div>

        {/* 风格选择（换风格展开） */}
        {showStylePicker && (
          <div className="flex flex-wrap gap-1 mb-3">
            {STYLE_OPTIONS.map((s) => (
              <button
                key={s.value}
                className={`text-[10px] px-2 py-1 rounded-full transition-colors ${
                  activeStyle === s.value
                    ? 'bg-brand text-white'
                    : 'bg-gray-100 dark:bg-gray-700 text-text-secondary hover:text-brand'
                }`}
                onClick={() => selectStyle(s.value)}
              >
                {s.label}
              </button>
            ))}
          </div>
        )}

        {/* SSE 串流结果 */}
        {(streaming || streamResult) && (
          <div className="bg-green-50 dark:bg-green-900/20 rounded-xl p-3 mb-3">
            <div className="flex items-center gap-2 mb-1.5">
              <span className="text-[10px] text-green-600 font-medium">AI 改写结果</span>
              {streaming ? (
                <span className="text-[10px] text-amber-500 animate-pulse">生成中...</span>
              ) : (
                <span className="text-[10px] text-green-500 font-medium">✓ 完成</span>
              )}
            </div>
            <div className="text-xs text-text-primary whitespace-pre-wrap leading-relaxed max-h-32 overflow-y-auto">
              {streamResult}
              {streaming && <span className="inline-block w-1 h-4 bg-brand ml-0.5 animate-pulse align-middle"></span>}
            </div>
          </div>
        )}

        {/* 操作按钮 */}
        <div className="flex gap-2">
          {streamResult && !streaming && (
            <>
              <button
                className="flex-1 py-2.5 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 transition-colors"
                onClick={applyResult}
              >
                替换原文
              </button>
              <button
                className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs font-medium hover:text-red-500 transition-colors"
                onClick={reset}
              >
                放弃
              </button>
            </>
          )}
          {streaming && (
            <button
              className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs font-medium"
              disabled
            >
              生成中...
            </button>
          )}
        </div>
      </div>

      {/* Backdrop */}
      <div className="fixed inset-0" onClick={onClose} />
    </div>,
    document.body
  )
}
