import { useState, useMemo, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useUserProfileStore } from '@/stores/userProfile'
import PhaseHint from '@/components/PhaseHint.jsx'
import BreakerIcon from '@/components/BreakerIcon.jsx'

// 球状标签选项
const BALL_TAG_OPTIONS = [
  { id: 'tech', label: '科技数码', size: 1.1, selected: false },
  { id: 'ai', label: 'AI工具', size: 1.2, selected: false },
  { id: 'lifestyle', label: '日常生活', size: 1.0, selected: false },
  { id: 'food', label: '美食探店', size: 0.95, selected: false },
  { id: 'travel', label: '旅行风光', size: 1.05, selected: false },
  { id: 'fashion', label: '时尚穿搭', size: 1.0, selected: false },
  { id: 'tutorial', label: '教程干货', size: 1.15, selected: false },
  { id: 'game', label: '游戏电竞', size: 1.05, selected: false },
  { id: 'insight', label: '行业洞察', size: 0.95, selected: false },
  { id: 'sports', label: '健身运动', size: 1.0, selected: false },
  { id: 'finance', label: '投资理财', size: 0.9, selected: false },
  { id: 'entertain', label: '娱乐影视', size: 1.0, selected: false },
]

// 数据表格模拟数据
const MOCK_DATA = {
  tech: { heatCount: 3, comp: '中', friendlyStars: 4, heatColor: 'text-green-500', compColor: 'text-yellow-500' },
  ai: { heatCount: 4, comp: '高', friendlyStars: 3, heatColor: 'text-green-500', compColor: 'text-red-500' },
  lifestyle: { heatCount: 2, comp: '高', friendlyStars: 5, heatColor: 'text-yellow-500', compColor: 'text-red-500' },
  food: { heatCount: 3, comp: '中', friendlyStars: 4, heatColor: 'text-green-500', compColor: 'text-yellow-500' },
  travel: { heatCount: 2, comp: '中', friendlyStars: 3, heatColor: 'text-yellow-500', compColor: 'text-yellow-500' },
  fashion: { heatCount: 3, comp: '高', friendlyStars: 2, heatColor: 'text-green-500', compColor: 'text-red-500' },
  tutorial: { heatCount: 2, comp: '低', friendlyStars: 5, heatColor: 'text-yellow-500', compColor: 'text-green-500' },
  game: { heatCount: 4, comp: '高', friendlyStars: 2, heatColor: 'text-green-500', compColor: 'text-red-500' },
  insight: { heatCount: 1, comp: '低', friendlyStars: 3, heatColor: 'text-text-tertiary', compColor: 'text-green-500' },
  sports: { heatCount: 2, comp: '低', friendlyStars: 4, heatColor: 'text-yellow-500', compColor: 'text-green-500' },
  finance: { heatCount: 3, comp: '中', friendlyStars: 2, heatColor: 'text-green-500', compColor: 'text-yellow-500' },
  entertain: { heatCount: 4, comp: '高', friendlyStars: 3, heatColor: 'text-green-500', compColor: 'text-red-500' },
}

// 刷卡卡片
const MOCK_CARDS = [
  { id: 'c1', icon: 'sparkles', title: 'AI 工具最新动态', description: '追踪 ChatGPT、Claude 等 AI 产品更新，做第一手解读', category: 'ai_tool' },
  { id: 'c2', icon: 'flame', title: '科技热点快评', description: '紧跟科技圈大事件，快速输出观点和深度分析', category: 'hot_topic' },
  { id: 'c3', icon: 'chart', title: '数据可视化故事', description: '用数据讲好科技故事，直观展示趋势和洞察', category: 'data_story' },
  { id: 'c4', icon: 'ruler', title: '产品对比测评', description: '横评对比同类产品，帮用户做出选择', category: 'comparison' },
  { id: 'c5', icon: 'bulb', title: 'AI 教程/干货', description: 'Step by Step 教用户使用 AI 工具提升效率', category: 'tutorial' },
  { id: 'c6', icon: 'scroll', title: '科技行业洞察', description: '深度分析行业趋势、商业模式和未来方向', category: 'insight' },
  { id: 'c7', icon: 'user', title: '程序员日常/Vlog', description: '轻松记录技术人的工作生活，建立真实人设', category: 'lifestyle' },
  { id: 'c8', icon: 'play', title: 'AI+创意/娱乐', description: '用 AI 做有趣的内容：AI 绘画、AI 音乐、AI 视频', category: 'entertainment' },
]

export default function Onboarding() {
  const navigate = useNavigate()
  const profile = useUserProfileStore()
  const [currentIdx, setCurrentIdx] = useState(0)
  const [ballTags, setBallTags] = useState(BALL_TAG_OPTIONS)

  const selectedCount = useMemo(() => ballTags.filter(t => t.selected).length, [ballTags])

  const tableRows = useMemo(() => {
    const selected = ballTags.filter(t => t.selected).map(t => ({ ...MOCK_DATA[t.id], tag: t.label, id: t.id }))
    const rest = ballTags.filter(t => !t.selected).map(t => ({ ...MOCK_DATA[t.id], tag: t.label, id: t.id }))
    return [...selected, ...rest]
  }, [ballTags])

  const currentCard = MOCK_CARDS[currentIdx] || MOCK_CARDS[0]

  const toggleBallTag = useCallback((id) => {
    setBallTags(prev => prev.map(t => t.id === id ? { ...t, selected: !t.selected } : t))
  }, [])

  const submitBallTags = useCallback(() => {
    const selected = ballTags.filter(t => t.selected).map(t => t.id)
    profile.answerQ3(selected)
  }, [ballTags, profile])

  const advance = useCallback(() => {
    if (currentIdx < MOCK_CARDS.length - 1) {
      setCurrentIdx(prev => prev + 1)
    } else if (profile.swipeCount >= 3) {
      profile.finishSwiping()
    }
  }, [currentIdx, profile])

  const onLike = useCallback(() => {
    profile.recordPreference(currentCard, 'like')
    advance()
  }, [currentCard, profile, advance])

  const onDislike = useCallback(() => {
    profile.recordPreference(currentCard, 'dislike')
    advance()
  }, [currentCard, profile, advance])

  const onSkip = useCallback(() => {
    profile.recordPreference(currentCard, 'skip')
    advance()
  }, [currentCard, profile, advance])

  const goTopics = useCallback(() => {
    navigate('/topics')
  }, [navigate])

  // ===== Phase 0: Diagnosis =====
  const renderDiagnosis = () => {
    const { q1, q2 } = profile.diagnosisAnswers

    // Q1
    if (!q1) {
      return (
        <>
          <header className="mb-8 text-center">
            <h1 className="ui-title mb-2">认识你</h1>
            <p className="ui-subtitle">先聊聊你的情况，帮你找到最合适的起点</p>
            <button
              className="mt-3 text-xs font-medium underline opacity-70 hover:opacity-100"
              onClick={() => { profile.skipOnboarding(); goTopics() }}
            >
              跳过，直接开始
            </button>
          </header>
          <div className="ui-card p-6">
            <h3 className="font-bold text-text-primary mb-4 text-base">Q1：你之前有过博主/发布经验吗？</h3>
            <div className="flex gap-3">
              <button
                className="ui-btn-primary flex-1 py-4"
                onClick={() => profile.answerQ1('has_experience')}
              >
                有经验
              </button>
              <button
                className="ui-btn-ghost flex-1 py-4"
                onClick={() => profile.answerQ1('no_experience')}
              >
                没有经验
              </button>
            </div>
          </div>
        </>
      )
    }

    // Q2 (有经验分支)
    if (q1 === 'has_experience' && !q2) {
      return (
        <>
          <PhaseHint stage={null} msg="正在了解你的经验深度..." />
          <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-6 border border-gray-100 dark:border-gray-700 mt-4">
            <h3 className="font-medium text-text-primary mb-4">Q2：有账号吗？粉丝量级多少？</h3>
            <div className="flex gap-3">
              <button
                className="flex-1 py-4 rounded-xl bg-brand/10 dark:bg-brand/20 text-brand font-medium hover:bg-brand/20 dark:hover:bg-brand/30 transition-all active:scale-95"
                onClick={() => profile.answerQ2('has_account')}
              >
                有账号
              </button>
              <button
                className="flex-1 py-4 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-all active:scale-95"
                onClick={() => profile.answerQ2('new_account')}
              >
                新账号
              </button>
            </div>
          </div>
        </>
      )
    }

    // Q3 (无经验分支)
    return (
      <>
        <PhaseHint stage={3} msg="你将获得从选题到发布的全程引导" />
        <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-6 border border-gray-100 dark:border-gray-700 mt-4">
          <h3 className="font-medium text-text-primary mb-4">Q3：你喜欢什么？爱看什么？想做什么？</h3>
          <p className="text-xs text-text-tertiary mb-4">选好后点"下一步"看数据表格</p>
          <div className="flex flex-wrap gap-2 justify-center mb-4">
            {ballTags.map((tag) => (
              <span
                key={tag.id}
                className={`inline-block px-3 py-2 rounded-full text-sm cursor-pointer select-none transition-all duration-200 active:scale-90 ${
                  tag.selected
                    ? 'bg-brand text-white shadow-md scale-105'
                    : 'bg-gray-100 dark:bg-gray-700 text-text-secondary hover:bg-gray-200 dark:hover:bg-gray-600'
                }`}
                style={{ fontSize: `${tag.size}rem` }}
                onClick={() => toggleBallTag(tag.id)}
              >
                {tag.label}
              </span>
            ))}
          </div>
          <button
            className="w-full py-3 rounded-xl bg-accent text-white font-medium hover:bg-accent-hover transition-colors disabled:opacity-30"
            disabled={selectedCount === 0}
            onClick={submitBallTags}
          >
            下一步：看数据表格 →
          </button>
        </div>
      </>
    )
  }

  // ===== Phase 1: DataTable =====
  const renderDataTable = () => (
    <>
      <header className="mb-4 text-center">
        <h2 className="font-display text-xl text-text-primary mb-1">赛道数据</h2>
        <p className="text-xs text-text-tertiary">你可以看背后数据自主决策</p>
      </header>
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-lg border border-gray-100 dark:border-gray-700 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 dark:bg-gray-750 text-text-tertiary text-xs">
              <th className="py-2 px-3 text-left">#</th>
              <th className="py-2 px-3 text-left">赛道</th>
              <th className="py-2 px-3 text-right">热度</th>
              <th className="py-2 px-3 text-right">竞争</th>
              <th className="py-2 px-3 text-right">新手友好</th>
            </tr>
          </thead>
          <tbody>
            {tableRows.map((row, i) => (
              <tr
                key={row.id}
                className={`border-t border-gray-100 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-750 transition-colors ${
                  row.tag === (profile.selectedBallTags[0]?.label || '') ? 'bg-brand/5 dark:bg-brand/10' : ''
                }`}
              >
                <td className="py-3 px-3 text-text-tertiary">{i + 1}</td>
                <td className="py-3 px-3 font-medium text-text-primary">{row.tag}</td>
                <td className="py-3 px-3 text-right">
                  <span className={`inline-flex items-center gap-0.5 ${row.heatColor}`}>
                    {Array.from({ length: row.heatCount }).map((_, n) => (
                      <BreakerIcon key={n} name="flame" size="xs" />
                    ))}
                  </span>
                </td>
                <td className="py-3 px-3 text-right">
                  <span className={`text-xs ${row.compColor}`}>{row.comp}</span>
                </td>
                <td className="py-3 px-3 text-right text-text-tertiary">
                  <span className="inline-flex items-center gap-0.5">
                    {Array.from({ length: row.friendlyStars }).map((_, n) => (
                      <BreakerIcon key={n} name="star" size="xs" />
                    ))}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-6 flex gap-3">
        <button
          className="flex-1 py-3 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-sm hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
          onClick={() => profile.gotoBallTags?.() || (profile.onboardingPhase = 'diagnosis')}
        >
          返回调整
        </button>
        <button
          className="flex-1 py-3 rounded-xl bg-accent text-white font-medium text-sm hover:bg-accent-hover transition-colors"
          onClick={() => profile.confirmTable()}
        >
          确认，继续 →
        </button>
      </div>
    </>
  )

  // ===== Phase 2: Swipe =====
  const renderSwipe = () => (
    <>
      <PhaseHint stage={profile.userStage} msg={profile.stageLabel} />
      <header className="mb-4 text-center mt-4">
        <h2 className="font-display text-xl text-text-primary mb-1">刷一刷微调</h2>
        <p className="text-sm text-text-secondary">快速确认喜欢/不喜欢的内容方向</p>
      </header>

      <div className="relative mb-4" style={{ minHeight: '320px' }}>
        <div className="swipe-card bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-6 border border-gray-100 dark:border-gray-700">
          <div className="text-5xl mb-3 text-center text-brand" style={{ color: 'var(--page-accent)' }}>
            <BreakerIcon name={currentCard.icon} size="2xl" />
          </div>
          <h3 className="font-display text-lg text-text-primary mb-2">{currentCard.title}</h3>
          <p className="text-sm text-text-secondary mb-6">{currentCard.description}</p>
          <div className="flex gap-2 justify-center">
            <button
              className="flex-1 py-3 rounded-xl bg-red-50 dark:bg-red-900/20 text-red-500 font-medium hover:bg-red-100 dark:hover:bg-red-900/30 transition-all active:scale-95"
              onClick={onDislike}
            >
              <BreakerIcon name="thumbsdown" size="sm" /> 不喜欢
            </button>
            <button
              className="flex-1 py-3 rounded-xl bg-gray-50 dark:bg-gray-700 text-text-tertiary font-medium hover:bg-gray-100 dark:hover:bg-gray-600 transition-all active:scale-95"
              onClick={onSkip}
            >
              跳过
            </button>
            <button
              className="flex-1 py-3 rounded-xl bg-green-50 dark:bg-green-900/20 text-green-500 font-medium hover:bg-green-100 dark:hover:bg-green-900/30 transition-all active:scale-95"
              onClick={onLike}
            >
              <BreakerIcon name="thumbsup" size="sm" /> 喜欢
            </button>
          </div>
        </div>
      </div>

      <div className="text-center">
        <p className="text-xs text-text-tertiary mb-2">已刷 {profile.swipeCount}/{MOCK_CARDS.length} 张</p>
        <div className="w-48 mx-auto h-1.5 bg-gray-100 dark:bg-gray-700 rounded-full overflow-hidden">
          <div
            className="h-full bg-brand rounded-full transition-all duration-300"
            style={{
              width: `${Math.min(100, (profile.swipeCount / MOCK_CARDS.length) * 100)}%`,
              background: 'var(--page-accent)',
            }}
          />
        </div>
        {profile.swipeCount >= 3 && (
          <button
            className="mt-4 px-6 py-2 rounded-lg bg-brand text-white text-sm font-medium hover:bg-brand-light transition-colors"
            style={{ background: 'var(--page-accent)' }}
            onClick={() => profile.finishSwiping()}
          >
            我喜欢这个方向 →
          </button>
        )}
      </div>
    </>
  )

  // ===== Phase 3: Identity =====
  const renderIdentity = () => (
    <>
      <header className="mb-4 text-center">
        <h2 className="font-display text-xl text-text-primary mb-1">确认你的定位</h2>
        <p className="text-sm text-text-secondary">根据你的偏好，系统推断如下</p>
      </header>
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-6 border border-gray-100 dark:border-gray-700 mb-6 space-y-4">
        <div>
          <label className="text-xs text-text-tertiary mb-1 block">赛道</label>
          <div className="flex flex-wrap gap-1">
            {profile.inferredNiche.split('\u3001').filter(Boolean).map((t) => (
              <span key={t} className="text-xs px-2 py-0.5 rounded-full bg-brand/10 text-brand">{t}</span>
            ))}
          </div>
        </div>
        <div>
          <label className="text-xs text-text-tertiary mb-1 block">风格</label>
          <p className="text-sm text-text-primary">{profile.inferredStyle}</p>
        </div>
        <div>
          <label className="text-xs text-text-tertiary mb-1 block">目标</label>
          <p className="text-sm text-text-primary">{profile.inferredGoal}</p>
        </div>
      </div>
      <div className="flex gap-3">
        <button
          className="flex-1 py-3 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-sm hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
          onClick={() => profile.onboardingPhase = 'swipe'}
        >
          调整
        </button>
        <button
          className="flex-1 py-3 rounded-xl bg-accent text-white font-medium text-sm hover:bg-accent-hover transition-colors"
          onClick={() => profile.confirmIdentity()}
        >
          确认，继续
        </button>
      </div>
    </>
  )

  // ===== Phase 4: Binding =====
  const renderBinding = () => (
    <>
      <header className="mb-6 text-center">
        <div className="text-5xl mb-3 text-brand animate-float-bob">
          <BreakerIcon name="party" size="2xl" />
        </div>
        <h2 className="font-display text-xl text-text-primary mb-1">定位完成</h2>
        <p className="text-sm text-text-secondary">绑定账号让选题更精准</p>
      </header>
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-lg p-6 border border-gray-100 dark:border-gray-700 mb-6">
        <h3 className="font-medium text-text-primary mb-3 text-sm">绑定后我能：</h3>
        <ul className="space-y-2 text-sm text-text-secondary">
          <li className="flex items-start gap-2">
            <BreakerIcon name="chart" size="sm" className="text-brand mt-0.5 shrink-0" /> 分析你的粉丝画像
          </li>
          <li className="flex items-start gap-2">
            <BreakerIcon name="chart" size="sm" className="text-brand mt-0.5 shrink-0" /> 追踪内容表现
          </li>
          <li className="flex items-start gap-2">
            <BreakerIcon name="target" size="sm" className="text-brand mt-0.5 shrink-0" /> 推荐更精准的选题
          </li>
        </ul>
      </div>
      <div className="space-y-3">
        <button
          className="w-full py-3 rounded-xl border border-gray-200 dark:border-gray-600 text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors flex items-center justify-center gap-2"
          disabled
        >
          <BreakerIcon name="link" size="sm" /> 绑定抖音/小红书（需要 OAuth）
        </button>
        <button
          className="w-full py-3 rounded-xl bg-accent text-white font-medium hover:bg-accent-hover transition-colors"
          onClick={() => { profile.skipBinding(); goTopics() }}
        >
          稍后再说，进入选题 →
        </button>
      </div>
    </>
  )

  // ===== Main Render =====
  const { onboardingPhase } = profile

  return (
    <div className="screen-0 min-h-screen px-4 pt-6 pb-8 max-w-lg mx-auto lg:max-w-4xl lg:px-8" data-page="discover">
      {onboardingPhase === 'diagnosis' && renderDiagnosis()}
      {onboardingPhase === 'dataTable' && renderDataTable()}
      {onboardingPhase === 'swipe' && renderSwipe()}
      {onboardingPhase === 'identity' && renderIdentity()}
      {onboardingPhase === 'binding' && renderBinding()}
    </div>
  )
}
