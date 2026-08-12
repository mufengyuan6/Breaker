// PowerHandoverDialog — AI 对话面板，位置随权力交接状态变化
const STATUS_LABELS = {
  draft_pending: '引导中',
  draft_confirmed: '助手模式',
  production_mode: '待命中',
}

const STATUS_BADGE_CLASSES = {
  draft_pending: 'bg-blue-100 dark:bg-blue-900/20 text-blue-600',
  draft_confirmed: 'bg-green-100 dark:bg-green-900/20 text-green-600',
  production_mode: 'bg-gray-100 dark:bg-gray-700 text-text-secondary',
}

const ROLE_DESCS = {
  draft_pending: 'AI 主导 · 居中引导',
  draft_confirmed: '用户主导 · AI 助手',
  production_mode: '渲染中 · AI 待命',
}

const MODE_HINTS = {
  draft_pending: '初稿前 AI 居中帮你捋思路；你可以自由对话、碰撞想法',
  draft_confirmed: '确认后 AI 退到右侧当助手；你在左侧主导列表和预览',
  production_mode: '渲染进行中，切换到其他页面等完成通知',
}

export default function PowerHandoverDialog({
  mode = 'draft_pending', // draft_pending | draft_confirmed | production_mode
  centered = false, // Whether AI is centered in layout
  messages,
  onConfirmDraft,
  onOpenDirector,
  onCancel,
}) {
  const statusLabel = STATUS_LABELS[mode] || mode
  const statusBadgeClass = STATUS_BADGE_CLASSES[mode] || ''
  const roleDesc = ROLE_DESCS[mode] || ''
  const modeHint = MODE_HINTS[mode] || ''

  const modeClass = centered ? 'w-full' : 'w-96 ml-auto'

  return (
    <div
      className={`power-handover-dialog rounded-2xl bg-white dark:bg-gray-800 shadow-lg border border-gray-100 dark:border-gray-700 transition-all duration-500 overflow-hidden ${modeClass}`}
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-gray-100 dark:border-gray-700">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-sm">🤖</span>
            <h3 className="text-xs font-bold text-text-primary">AI 对话</h3>
            <span className={`text-[10px] px-1.5 py-0.5 rounded-full ${statusBadgeClass}`}>{statusLabel}</span>
          </div>
          <span className="text-[10px] text-text-tertiary">{roleDesc}</span>
        </div>
        <p className="text-[10px] text-text-tertiary mt-1">{modeHint}</p>
      </div>

      {/* Chat area */}
      <div className="h-48 overflow-y-auto px-4 py-2 space-y-2 text-xs">
        {/* Draft pending: AI centered, guiding */}
        {mode === 'draft_pending' && (
          <div className="text-center py-8">
            <p className="text-lg mb-2">💬</p>
            <p className="text-xs text-text-secondary">我来帮你捋思路，碰撞想法</p>
            <p className="text-[10px] text-text-tertiary mt-1">说说你想要什么感觉的视频？</p>
          </div>
        )}

        {/* Draft confirmed */}
        {mode === 'draft_confirmed' && (
          <div className="text-center py-4">
            <p className="text-xs text-text-secondary">✓ 初稿已确认</p>
            <p className="text-[10px] text-text-tertiary mt-1">我退到右侧待命，你在左侧主导生产</p>
          </div>
        )}

        {/* Production mode */}
        {mode === 'production_mode' && (
          <div className="text-center py-4">
            <p className="text-xs text-text-secondary">⚡ 渲染进行中</p>
            <p className="text-[10px] text-text-tertiary mt-1">我在待命，需要修改时随时叫我</p>
          </div>
        )}

        {messages}
      </div>

      {/* Quick actions */}
      <div className="px-4 py-2 border-t border-gray-100 dark:border-gray-700 flex gap-2">
        {mode === 'draft_pending' && (
          <button
            className="flex-1 py-2 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 transition-colors"
            onClick={onConfirmDraft}
          >
            ✓ 确认初稿
          </button>
        )}
        {(mode === 'draft_confirmed' || mode === 'production_mode') && (
          <button
            className="flex-1 py-2 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs hover:text-brand transition-colors"
            onClick={onOpenDirector}
          >
            ✏️ 对话修改
          </button>
        )}
        <button
          className="px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs hover:text-red-500 transition-colors"
          onClick={onCancel}
        >
          取消
        </button>
      </div>
    </div>
  )
}
