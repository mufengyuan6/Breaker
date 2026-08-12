import BreakerIcon from './BreakerIcon.jsx'

export default function ProductionCard({ production, onRedo, onPause, onDiscard, onPreviewFrame, onPreviewFull, onApprove, onEditScript }) {
  const progressPercent = Math.min(100, Math.max(0, production.progress || 0))

  const statusLabel = {
    queued: '排队中',
    producing: '生产中',
    paused: '已暂停',
    completed: '等审核',
    failed: '失败',
  }[production.status] || production.status

  const statusBadge = {
    queued: 'bg-gray-100 text-text-secondary',
    producing: 'bg-brand/10 text-brand',
    paused: 'bg-amber-50 dark:bg-amber-900/20 text-amber-600',
    completed: 'bg-success/10 text-success',
    failed: 'bg-error/10 text-error',
  }[production.status] || 'bg-gray-100 text-text-secondary'

  const statusBorder = {
    failed: 'border-l-4 border-error',
    completed: 'border-l-4 border-success',
    paused: 'border-l-4 border-amber-400',
  }[production.status] || ''

  const phaseLabel = production._phaseName || {
    phase1: 'Phase 1: 选题解构',
    phase2: 'Phase 2: 素材准备 · 分镜',
    phase3: 'Phase 3: 画面生成 · 渲染',
    phase4: 'Phase 4: 质量校验',
  }[production.phase] || ''

  const degradationNote = {
    template: '降级到模板渲染',
    subtitle: '降级到纯字幕动效',
  }[production.degradation_level] || production.degradation_reason || '降级渲染'

  return (
    <div className={`production-card bg-surface-light dark:bg-surface-dark rounded-lg shadow-md p-4 ${statusBorder}`}>
      <div className="flex items-start justify-between mb-3">
        <div>
          <h3 className="font-display text-base text-text-primary">
            {production.topic_keyword || production.topic_id}
          </h3>
          {phaseLabel && <span className="text-xs text-text-tertiary">{phaseLabel}</span>}
        </div>
        <span className={`inline-block px-2 py-1 rounded-sm text-xs font-medium ${statusBadge}`}>
          {statusLabel}
        </span>
      </div>

      {/* 进度条 */}
      {production.status === 'producing' && (
        <div className="mb-3">
          <div className="w-full h-2 bg-gray-100 dark:bg-gray-800 rounded-full overflow-hidden">
            <div className="h-full bg-brand rounded-full transition-all duration-300" style={{ width: `${progressPercent}%` }} />
          </div>
          <div className="flex justify-between mt-1">
            <span className="text-xs text-text-tertiary">{progressPercent}%</span>
            <span className="text-xs font-medium text-brand">{production._phaseName || ''}</span>
          </div>
        </div>
      )}

      {/* 失败信息 */}
      {production.status === 'failed' && (
        <div className="mb-3 p-2 rounded-md bg-red-50 dark:bg-red-900/20">
          <p className="text-xs text-error">{production.error || '生产失败，请重试'}</p>
        </div>
      )}

      {/* 降级信息 */}
      {production.degradation_level && (
        <div className="mb-2 p-2 rounded-md bg-amber-50 dark:bg-amber-900/20">
          <p className="text-xs text-warning">{degradationNote}</p>
        </div>
      )}

      {/* 完成信息 */}
      {production.status === 'completed' && production.result && (
        <div className="mb-2 text-xs text-text-secondary">
          {production.result.duration_sec && <span>时长 {production.result.duration_sec}s</span>}
          {production.result.resolution && <span className="ml-2">{production.result.resolution}</span>}
          {production.result.harness_passed && (
            <span className="ml-2 text-green-500 flex items-center gap-1"><BreakerIcon name="check" size="xs" /> 质检通过</span>
          )}
        </div>
      )}

      {/* 操作按钮：生产中 → 暂停 / 丢弃 / 预览当前帧 */}
      {production.status === 'producing' && (
        <div className="flex items-center gap-2">
          <button
            className="flex-1 py-2 rounded-md text-sm font-medium bg-amber-50 dark:bg-amber-900/20 text-amber-600 hover:bg-amber-100 dark:hover:bg-amber-900/30 transition-colors"
            onClick={() => onPause(production.id)}
          >
            <BreakerIcon name="pause" size="xs" /> 暂停
          </button>
          <button
            className="py-2 px-3 rounded-md text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
            onClick={() => onPreviewFrame(production.id)}
          >
            <BreakerIcon name="eye" size="xs" /> 预览当前帧
          </button>
          <button
            className="py-2 px-3 rounded-md text-sm text-red-400 hover:bg-red-50 dark:hover:bg-red-900/10 transition-colors"
            onClick={() => onDiscard(production.id)}
          >
            <BreakerIcon name="trash" size="xs" /> 丢弃
          </button>
        </div>
      )}

      {/* 操作按钮：完成 → Checkpoint B（通过/改文案/重做）+ 完整预览 */}
      {production.status === 'completed' && (
        <div className="space-y-2">
          <button
            className="w-full py-2 rounded-md text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
            onClick={() => onPreviewFull(production.id)}
          >
            <BreakerIcon name="eye" size="xs" /> 完整预览
          </button>
          {/* Checkpoint B 审核区 */}
          <div className="flex gap-2">
            <button
              className="flex-1 py-2 rounded-md text-sm font-medium bg-green-500 text-white hover:bg-green-600 transition-colors"
              onClick={() => onApprove(production.id)}
            >
              <BreakerIcon name="check" size="xs" /> 通过
            </button>
            <button
              className="flex-1 py-2 rounded-md text-sm font-medium bg-amber-50 dark:bg-amber-900/20 text-amber-600 hover:bg-amber-100 dark:hover:bg-amber-900/30 transition-colors"
              onClick={() => onEditScript(production.id)}
            >
              <BreakerIcon name="edit" size="xs" /> 改文案
            </button>
            <button
              className="flex-1 py-2 rounded-md text-sm font-medium bg-gray-100 dark:bg-gray-700 text-text-secondary hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
              onClick={() => onRedo(production.id)}
            >
              <BreakerIcon name="refresh" size="xs" /> 重做
            </button>
          </div>
        </div>
      )}

      {/* 操作按钮：失败 → 重做 */}
      {production.status === 'failed' && (
        <div className="flex items-center gap-2">
          <button
            className="flex-1 py-2 rounded-md text-sm font-medium bg-brand text-white hover:bg-brand-light transition-colors"
            onClick={() => onRedo(production.id)}
          >
            <BreakerIcon name="refresh" size="xs" /> 重做
          </button>
        </div>
      )}
    </div>
  )
}
