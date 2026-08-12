import { useState } from 'react'

// SchedulePanel — 排期面板（嵌入作品页），支持时令+历史数据引导
const PLATFORMS = [
  { value: 'douyin', label: '抖音' },
  { value: 'xiaohongshu', label: '小红书' },
  { value: 'bilibili', label: 'B站' },
]

export default function SchedulePanel({ work = null, bestTime = '', saving = false, scheduleTime = '', onClose, onConfirm, onScheduleTimeChange }) {
  const [platform, setPlatform] = useState('douyin')

  const contentTypeLabel = work?.content_type
    ? { video: '🎬 视频', image_text: '🖼 图文', text: '📝 文案' }[work.content_type]
    : '🎬 视频'

  return (
    <div className="schedule-panel bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-bold text-text-primary">排期发布</h3>
        <button className="text-text-tertiary hover:text-text-secondary text-lg leading-none" onClick={onClose}>&times;</button>
      </div>

      {/* Work info */}
      <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3 mb-4">
        <p className="text-sm font-medium text-text-primary">{work?.title}</p>
        <p className="text-xs text-text-tertiary mt-0.5">{work?.topic_keyword}</p>
        <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-gray-100 dark:bg-gray-600 text-text-secondary mt-1.5 inline-block">
          {contentTypeLabel}
        </span>
      </div>

      {/* Platform picker */}
      <label className="block text-xs font-medium text-text-secondary mb-1">发布平台</label>
      <div className="flex gap-2 mb-3">
        {PLATFORMS.map((p) => (
          <button
            key={p.value}
            className={`flex-1 py-2 rounded-xl text-xs font-medium border transition-colors ${
              platform === p.value
                ? 'border-brand bg-brand/10 text-brand'
                : 'border-gray-200 dark:border-gray-600 text-text-secondary'
            }`}
            onClick={() => setPlatform(p.value)}
          >
            {p.label}
          </button>
        ))}
      </div>

      {/* Best time hint */}
      {bestTime && (
        <div className="bg-accent/5 dark:bg-accent/10 rounded-xl p-2.5 mb-3">
          <div className="flex items-center gap-2">
            <span className="text-[10px]">💡</span>
            <span className="text-[10px] text-text-secondary">
              你之前在这个时段发效果最好：<strong>{bestTime}</strong>
            </span>
          </div>
        </div>
      )}

      {/* Time picker */}
      <label className="block text-xs font-medium text-text-secondary mb-1">发布时间</label>
      <input
        value={scheduleTime}
        type="datetime-local"
        className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-4"
        onChange={(e) => onScheduleTimeChange(e.target.value)}
      />

      {/* Confirm */}
      <button
        className="w-full py-3 rounded-xl bg-brand text-white text-sm font-semibold hover:brightness-110 transition-colors disabled:opacity-50"
        disabled={saving}
        onClick={onConfirm}
      >
        {saving ? '排期中...' : '确认排期'}
      </button>
    </div>
  )
}
