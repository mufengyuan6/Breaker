const STAGE_EMOJIS = { 1: '⭐', 2: '🔥', 3: '🌱' }
const THEME_DEFAULT = ['通用创作', '待探索']

const ALPHA_OPTIONS = [
  { value: 'conservative', label: '保守' },
  { value: 'balanced', label: '均衡' },
  { value: 'aggressive', label: '激进' },
]

// ProfileOverview — 被动画像概览（Screen5）
export default function ProfileOverview({ profile = null, stage = 3, alpha = 'balanced', onSetAlpha }) {
  const avatarEmoji = STAGE_EMOJIS[stage] || '🌱'
  const themeLabel = (profile?.themeContext || ['通用'])[0]

  const topPreferences = (() => {
    const prefs = profile?.preferences
    if (!prefs) return []
    const keys = Object.keys(prefs).slice(0, 5)
    const max = Math.max(...keys.map((k) => prefs[k]), 1)
    return keys.map((k) => ({
      key: k,
      label: { ai_tool: 'AI工具', tutorial: '教程', lifestyle: '生活', insight: '分析', tech: '科技' }[k] || k,
      pct: Math.round((prefs[k] / max) * 100),
    }))
  })()

  return (
    <div className="profile-overview bg-surface rounded-2xl shadow-sm p-5">
      <div className="flex items-center gap-3 mb-4">
        <div className="w-10 h-10 rounded-full bg-brand/10 flex items-center justify-center text-brand text-lg">
          {avatarEmoji}
        </div>
        <div>
          <h3 className="text-sm font-bold text-text-primary">{profile?.accountName || '创作者'}</h3>
          <p className="text-[10px] text-text-tertiary">
            阶段{stage} · {themeLabel}
          </p>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded-full bg-brand/10 text-brand font-medium ml-auto">
          自动更新
        </span>
      </div>

      {/* Stage */}
      <div className="grid grid-cols-3 gap-2 mb-4">
        <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5 text-center">
          <div className="text-lg mb-0.5">{stage}</div>
          <div className="text-[10px] text-text-tertiary">阶段</div>
        </div>
        <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5 text-center">
          <div className="text-lg mb-0.5">{profile?.totalWorks || 0}</div>
          <div className="text-[10px] text-text-tertiary">作品</div>
        </div>
        <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5 text-center">
          <div className="text-lg mb-0.5">{profile?.collections || 0}</div>
          <div className="text-[10px] text-text-tertiary">收藏</div>
        </div>
      </div>

      {/* Preference vector */}
      {profile?.preferences && (
        <div className="space-y-1.5 mb-4">
          <div className="text-[10px] text-text-tertiary font-medium">偏好维度</div>
          {topPreferences.map((p) => (
            <div key={p.key} className="flex items-center gap-2">
              <span className="text-[10px] text-text-secondary w-16">{p.label}</span>
              <div className="flex-1 h-1.5 bg-gray-200 dark:bg-gray-600 rounded-full overflow-hidden">
                <div className="h-full bg-brand rounded-full transition-all" style={{ width: `${p.pct}%` }} />
              </div>
              <span className="text-[10px] text-text-tertiary font-mono">{p.pct}%</span>
            </div>
          ))}
        </div>
      )}

      {/* Theme context */}
      <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3 mb-4">
        <span className="text-[10px] text-text-tertiary block mb-1">全局主题上下文</span>
        <div className="flex flex-wrap gap-1">
          {(profile?.themeContext || THEME_DEFAULT).map((t) => (
            <span key={t} className="text-[10px] px-2 py-0.5 rounded-full bg-brand/5 text-brand font-medium">
              {t}
            </span>
          ))}
        </div>
      </div>

      {/* Alpha preset */}
      <div className="flex items-center justify-between py-2 border-t border-gray-100 dark:border-gray-800">
        <span className="text-xs text-text-secondary">记忆权重</span>
        <div className="flex gap-1">
          {ALPHA_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              className={`text-[10px] px-2 py-1 rounded-full transition-colors ${
                alpha === opt.value
                  ? 'bg-brand text-white'
                  : 'bg-gray-100 dark:bg-gray-700 text-text-secondary hover:text-brand'
              }`}
              onClick={() => onSetAlpha(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
