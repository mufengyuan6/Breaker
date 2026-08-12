import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useStrategyReportStore } from '@/stores/strategyReport'
import { useQueueStore } from '@/stores/queue'
import { useAppStore } from '@/stores/app'
import { useUserProfileStore } from '@/stores/userProfile'
import TopicCard from '@/components/TopicCard.jsx'
import SkeletonLoader from '@/components/SkeletonLoader.jsx'
import DataSourceStatusBar from '@/components/DataSourceStatusBar.jsx'
import PersonalRecommend from '@/components/PersonalRecommend.jsx'
import PenetrationTip from '@/components/PenetrationTip.jsx'
import PageDecor from '@/components/PageDecor.jsx'
import BreakerIcon from '@/components/BreakerIcon.jsx'
import api from '@/api/client'

const CATEGORIES = [
  { value: 'ai_tool', label: 'AI工具' },
  { value: 'comparison', label: '对比评测' },
  { value: 'tutorial', label: '教程攻略' },
  { value: 'lifestyle', label: '生活Vlog' },
  { value: 'insight', label: '深度分析' },
]

const FORMAT_OPTIONS = [
  { value: 'text', label: '纯文字' },
  { value: 'image', label: '图文' },
  { value: 'video', label: '视频' },
]

const STYLE_OPTIONS = [
  { value: 'simple', label: '简单拼接' },
  { value: 'dynamic', label: '丰富动感' },
]

export default function Screen1() {
  const navigate = useNavigate()
  const strategyStore = useStrategyReportStore()
  const queueStore = useQueueStore()
  const appStore = useAppStore()
  const profileStore = useUserProfileStore()

  const [viewMode, setViewMode] = useState('list')
  const [swipeIdx, setSwipeIdx] = useState(0)
  const [showAddTopic, setShowAddTopic] = useState(false)
  const [newTopicKeyword, setNewTopicKeyword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [strategyExpanded, setStrategyExpanded] = useState(false)
  const [guardExpanded, setGuardExpanded] = useState(false)
  const [guardStatus, setGuardStatus] = useState(null)
  const [showAdjustPanel, setShowAdjustPanel] = useState(false)
  const [adjustCategory, setAdjustCategory] = useState('')
  const [adjustFormat, setAdjustFormat] = useState('video')
  const [adjustStyle, setAdjustStyle] = useState('dynamic')

  // Personal recommend
  const [personalTopics, setPersonalTopics] = useState([])
  const personalTopicsForComponent = useMemo(() =>
    personalTopics.map((r) => ({
      id: r.id,
      keyword: r.label || r.keyword,
      score: r.score || 80,
    })),
    [personalTopics]
  )

  // Penetration
  const [penetrationData, setPenetrationData] = useState(null)

  const topics = strategyStore.topics
  const selectedTopics = strategyStore.selectedTopics
  const strategyReport = strategyStore.strategyReport
  const lastUpdated = strategyStore.lastUpdated
  const hasTopics = strategyStore.hasTopics

  const swipeTopics = useMemo(() => {
    return [...topics].sort((a, b) => (b.score || 0) - (a.score || 0))
  }, [topics])

  const swipeSelected = useMemo(() => {
    const t = swipeTopics[swipeIdx]
    return t ? isSelected(t.topic_id) : false
  }, [swipeTopics, swipeIdx, selectedTopics])

  function isSelected(topicId) {
    return selectedTopics.some((t) => t.topic_id === topicId)
  }

  function onSelectTopic(topic) {
    if (isSelected(topic.topic_id)) {
      strategyStore.deselectTopic(topic.topic_id)
    } else {
      strategyStore.selectTopic(topic.topic_id)
    }
  }

  function onSwipeSelect(topic) {
    onSelectTopic(topic)
  }

  function onFormatChange(topic, format) {
    topic._format = format
    if (format !== 'video') {
      topic._style = ''
    } else if (!topic._style) {
      topic._style = 'dynamic'
    }
  }

  function onStyleChange(topic, style) {
    topic._style = style
  }

  async function checkpointA() {
    let ok = 0
    for (const topic of selectedTopics) {
      const format = topic._format || topic.format || topic.content_type || 'video'
      const style = format === 'video' ? (topic._style || 'dynamic') : ''
      let productionId = topic.topic_id || topic.id
      try {
        const res = await api.post('/topics/select', {
          topic_id: topic.topic_id || topic.id,
          user_id: 'demo_user',
        })
        if (res?.production_id) productionId = res.production_id
      } catch (e) {
        console.warn('topics/select failed, local queue only:', e?.message || e)
      }
      queueStore.addToQueue({
        id: productionId,
        production_id: productionId,
        topic_id: topic.topic_id || topic.id,
        topic_keyword: topic.keyword,
        format,
        content_type: format,
        style,
        status: 'queued',
        progress: 0,
      })
      appStore.addToProductionQueue(topic)
      ok += 1
    }
    navigate('/production')
  }

  function applyAdjust() {
    if (adjustCategory) {
      const filtered = topics.filter((t) => t.category === adjustCategory)
      if (filtered.length > 0) {
        const rest = topics.filter((t) => t.category !== adjustCategory)
        strategyStore.topics = [...filtered, ...rest]
      }
    }
    if (adjustFormat) {
      for (const t of selectedTopics) {
        t._format = adjustFormat
        if (adjustFormat === 'video' && adjustStyle) {
          t._style = adjustStyle
        }
      }
    }
    setShowAdjustPanel(false)
  }

  async function loadGuardStatus() {
    try {
      const data = await api.get('/guard/status')
      setGuardStatus(data)
    } catch (e) {
      setGuardStatus({
        copyright_filtered: 2,
        sensitive_filtered: 0,
        injection_filtered: 0,
        total_input: 7,
      })
    }
  }

  async function loadPersonalRecs() {
    try {
      const data = await api.get('/recommend/personal', { params: { user_id: 'demo_user' } })
      const recs = data?.recommendations || []
      if (recs.length > 0) {
        setPersonalTopics(recs.map((r, i) => ({
          id: r.topic_id || `r${i + 1}`,
          label: r.keyword || r.reason || `推荐${i + 1}`,
          keyword: r.keyword,
          score: r.score || 80,
          reason: r.reason,
        })))
        return
      }
    } catch (e) {
      console.warn('personal recommend API failed:', e?.message || e)
    }
    setPersonalTopics([
      { id: 'r1', label: 'AI工具测评', keyword: 'AI工具测评', score: 88 },
      { id: 'r2', label: '科技热点', keyword: '科技热点', score: 82 },
      { id: 'r3', label: '教程干货', keyword: '教程干货', score: 79 },
      { id: 'r4', label: '行业洞察', keyword: '行业洞察', score: 75 },
      { id: 'r5', label: '数据故事', keyword: '数据故事', score: 72 },
    ])
  }

  async function loadPenetrationHint() {
    try {
      const data = await api.get('/penetration/theme', { params: { user_id: 'demo_user' } })
      if (data?.content) {
        setPenetrationData({
          content: data.content,
          reason: data.recommendation_reason || '',
          options: data.options || [],
          state: data.trigger_state || 'recommend',
          type: 'theme',
        })
        return
      }
    } catch (e) {
      console.warn('penetration API failed:', e?.message || e)
    }
    setPenetrationData({
      content: `你上周「${profileStore.topInterests?.[0] || 'AI工具'}」表现好，要不要继续做这个方向？`,
      options: [
        { label: '试试看', action: 'adopt', value: 'continue' },
        { label: '跳过', action: 'dismiss', value: '' },
      ],
      state: 'recommend',
    })
  }

  function onPersonalConfirm(selectedIds) {
    const picked = personalTopics.filter((t) => selectedIds.includes(t.id))
    picked.forEach((t) => {
      strategyStore.selectTopic?.(t.id)
      queueStore.addToQueue({
        id: `rec_${t.id}_${Date.now()}`,
        topic_id: t.id,
        topic_keyword: t.label || t.keyword,
        format: 'video',
        content_type: 'video',
        style: 'dynamic',
      })
    })
    navigate('/production')
  }

  function onPenetrationAction(opt) {
    if (opt?.action === 'adopt') {
      // toast
    }
    setPenetrationData(null)
  }

  function skipPenetration() {
    setPenetrationData(null)
  }

  function addTopic() {
    const kw = newTopicKeyword.trim()
    if (!kw) return
    const topic = strategyStore.addManualTopic(kw)
    if (topic) {
      strategyStore.selectTopic(topic.topic_id)
    }
    setNewTopicKeyword('')
    setShowAddTopic(false)
  }

  useEffect(() => {
    if (!hasTopics) {
      setIsLoading(true)
      strategyStore.fetchTopics().finally(() => {
        setIsLoading(false)
      })
    }
    loadGuardStatus()
    loadPersonalRecs()
    loadPenetrationHint()
  }, [])

  return (
    <PageDecor className="screen-1" data-page="topics">
      <div className="min-h-screen px-4 pt-12 pb-8 max-w-lg mx-auto lg:max-w-4xl lg:px-8">
        <DataSourceStatusBar />

        <PersonalRecommend
          className="mb-5"
          personalTopics={personalTopicsForComponent}
          userStage={profileStore.stage || 2}
          onConfirm={onPersonalConfirm}
        />

        <PenetrationTip
          data={penetrationData}
          visible={!!penetrationData}
          position="inline"
          autoDismiss={0}
          onAction={onPenetrationAction}
          onDismiss={skipPenetration}
        />

        {guardStatus && (
          <div className="mb-3 ui-panel px-3 py-2.5 flex items-center gap-2 text-xs">
            <BreakerIcon name="shield" size="md" style={{ color: 'var(--page-accent)' }} />
            <span className="text-text-secondary">输入安全：</span>
            <span className="text-text-primary font-semibold">
              已过滤 {guardStatus.copyright_filtered} 条版权风险
              · {guardStatus.sensitive_filtered} 条敏感内容
              · {guardStatus.injection_filtered} 条注入攻击
            </span>
            <button
              className="ml-auto text-[10px] font-semibold hover:underline"
              style={{ color: 'var(--page-accent)' }}
              onClick={() => setGuardExpanded(!guardExpanded)}
            >
              {guardExpanded ? '收起 ▲' : '详情 ▼'}
            </button>
          </div>
        )}
        {guardExpanded && guardStatus && (
          <div className="mb-3 ui-panel px-4 py-3 text-xs space-y-1">
            <div className="flex justify-between">
              <span className="text-text-tertiary">版权水印检测</span>
              <span className="text-text-primary">{guardStatus.copyright_filtered} 条已过滤</span>
            </div>
            <div className="flex justify-between">
              <span className="text-text-tertiary">敏感话题检测</span>
              <span className="text-text-primary">{guardStatus.sensitive_filtered} 条已过滤</span>
            </div>
            <div className="flex justify-between">
              <span className="text-text-tertiary">Prompt 注入检测</span>
              <span className="text-text-primary">{guardStatus.injection_filtered} 条已过滤</span>
            </div>
            <div className="flex justify-between pt-1 border-t border-gray-100 dark:border-gray-700">
              <span className="text-text-tertiary">总输入条数</span>
              <span className="text-text-primary">{guardStatus.total_input} 条</span>
            </div>
          </div>
        )}

        {/* 策略报告 */}
        {strategyReport && (
          <div className="mb-6 ui-card p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-display text-base font-bold text-text-primary">今日选题策略</h2>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-medium text-text-secondary">
                  {lastUpdated ? new Date(lastUpdated).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : ''} 更新
                </span>
                <button
                  className="text-[10px] font-semibold hover:underline"
                  style={{ color: 'var(--page-accent)' }}
                  onClick={() => setStrategyExpanded(!strategyExpanded)}
                >
                  {strategyExpanded ? '收起 ▲' : '展开 ▼'}
                </button>
              </div>
            </div>
            <p className="text-sm text-text-secondary mb-1 font-medium">{strategyReport.summary}</p>
            {strategyReport.riskWarning && (
              <p className="text-xs text-amber-600 font-medium">{strategyReport.riskWarning}</p>
            )}
            <div className="flex flex-wrap gap-1.5 mt-3">
              {(strategyReport.hotKeywords || []).map((kw) => (
                <span key={kw} className="ui-chip text-[10px] !py-1 !px-2.5">{kw}</span>
              ))}
            </div>
            {strategyExpanded && (
              <>
                <div className="mt-3 pt-3 border-t border-gray-100 dark:border-white/10 space-y-2">
                  {strategyReport.candidates && strategyReport.candidates.length > 0 && (
                    <div className="space-y-1">
                      <p className="text-[10px] text-text-secondary font-bold">候选选题 TOP3</p>
                      {strategyReport.candidates.map((c) => (
                        <div key={c.id} className="flex items-center justify-between text-xs py-1.5">
                          <span className="text-text-primary font-medium">{c.title}</span>
                          <span className="font-bold" style={{ color: 'var(--page-accent)' }}>{c.score}分</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {strategyReport.totalCandidates && (
                    <div className="text-[10px] text-text-secondary">
                      共 {strategyReport.totalCandidates} 个候选选题
                    </div>
                  )}
                </div>
                <button
                  className="ui-btn-ghost mt-3 w-full py-2.5 text-xs flex items-center justify-center gap-1.5"
                  onClick={() => setShowAdjustPanel(true)}
                >
                  <BreakerIcon name="edit" size="sm" /> 调整方向
                </button>
              </>
            )}
          </div>
        )}

        {/* 视图切换 + 统计 */}
        <div className="flex items-end justify-between mb-5 gap-3">
          <div className="ui-title-bar mb-0 min-w-0">
            <h1 className="ui-title text-2xl" style={{ background: 'linear-gradient(180deg, #7C3AED, #A78BFA)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
              今天发什么
            </h1>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <span className="text-xs font-semibold text-text-secondary">共 {topics.length} 个</span>
            <button
              type="button"
              className={`ui-chip !py-1.5 !px-3 ${viewMode === 'swipe' ? 'is-active' : ''}`}
              onClick={() => setViewMode('swipe')}
            >
              刷一刷
            </button>
            <button
              type="button"
              className={`ui-chip !py-1.5 !px-3 ${viewMode === 'list' ? 'is-active' : ''}`}
              onClick={() => setViewMode('list')}
            >
              列表
            </button>
          </div>
        </div>

        {/* 加载骨架 */}
        {isLoading && (
          <div className="space-y-4">
            {[1, 2, 3].map((i) => (
              <SkeletonLoader key={i} variant="card" />
            ))}
          </div>
        )}

        {/* 空状态 */}
        {!isLoading && !hasTopics && (
          <div className="text-center py-16">
            <div className="text-5xl mb-4 text-text-tertiary">
              <BreakerIcon name="inbox" size="2xl" />
            </div>
            <p className="text-text-tertiary text-sm mb-2">今天还没有选题</p>
            <button
              className="text-sm text-brand hover:underline"
              onClick={() => setShowAddTopic(true)}
            >
              手动添加选题
            </button>
          </div>
        )}

        {/* 刷一刷模式 */}
        {!isLoading && hasTopics && viewMode === 'swipe' && (
          <>
            <div className="relative mb-6" style={{ minHeight: '380px' }}>
              <TopicCard
                topic={swipeTopics[swipeIdx] || {}}
                selected={swipeSelected}
                onSelect={onSwipeSelect}
              />
            </div>
            <div className="flex gap-3 justify-center mb-4">
              <button
                className="flex-1 py-2.5 rounded-xl bg-gray-50 dark:bg-gray-700 text-text-secondary text-sm font-medium hover:bg-gray-100 dark:hover:bg-gray-600 transition-all active:scale-95 disabled:opacity-30"
                disabled={swipeIdx <= 0}
                onClick={() => setSwipeIdx((p) => p - 1)}
              >
                ← 上一个
              </button>
              <button
                className="flex-1 py-2.5 rounded-xl bg-brand text-white text-sm font-medium hover:bg-brand-light transition-all active:scale-95 disabled:opacity-30"
                disabled={swipeIdx >= swipeTopics.length - 1}
                onClick={() => setSwipeIdx((p) => p + 1)}
              >
                下一个 →
              </button>
            </div>
            <p className="text-center text-xs text-text-tertiary">
              {swipeIdx + 1} / {swipeTopics.length}
            </p>
          </>
        )}

        {/* 列表模式 */}
        {!isLoading && hasTopics && viewMode === 'list' && (
          <div className="space-y-3">
            {topics.map((topic, index) => (
              <TopicCard
                key={topic.topic_id}
                topic={topic}
                selected={isSelected(topic.topic_id)}
                style={{ transitionDelay: `${index * 50}ms` }}
                onSelect={onSelectTopic}
              />
            ))}
          </div>
        )}

        {/* 选题队列 */}
        {selectedTopics.length > 0 && (
          <div className="mt-8">
            <div className="bg-surface-light dark:bg-surface-dark rounded-xl shadow-lg p-4 border border-gray-100 dark:border-gray-700">
              <p className="text-xs text-text-secondary mb-2">选题队列（已选 {selectedTopics.length}）</p>
              <div className="space-y-1 mb-3 max-h-40 overflow-y-auto">
                {selectedTopics.map((t, i) => (
                  <div key={t.topic_id} className="flex items-center justify-between text-sm py-1">
                    <span className="text-text-primary truncate flex-1">
                      <span className="text-text-tertiary text-xs mr-1">#{i + 1}</span>
                      {t.keyword}
                    </span>
                    <div className="flex items-center gap-1 ml-2 shrink-0">
                      <select
                        className="text-[10px] px-1 py-0.5 rounded border border-gray-200 dark:border-gray-600 bg-transparent text-text-primary"
                        value={t._format || t.format || 'video'}
                        onChange={(e) => onFormatChange(t, e.target.value)}
                      >
                        <option value="text">纯文字</option>
                        <option value="image">图文</option>
                        <option value="video">视频</option>
                      </select>
                      {(t._format || t.format) === 'video' && (
                        <select
                          className="text-[10px] px-1 py-0.5 rounded border border-gray-200 dark:border-gray-600 bg-transparent text-text-primary"
                          value={t._style || 'dynamic'}
                          onChange={(e) => onStyleChange(t, e.target.value)}
                        >
                          <option value="simple">简单拼接</option>
                          <option value="dynamic">丰富动感</option>
                        </select>
                      )}
                      <button
                        className="text-red-400 text-xs hover:text-red-600 ml-1"
                        onClick={() => strategyStore.deselectTopic(t.topic_id)}
                      >
                        移除
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <button
                className="w-full py-3 rounded-xl bg-accent text-white font-medium hover:bg-accent-hover transition-colors animate-btn-press"
                onClick={checkpointA}
              >
                <BreakerIcon name="check" size="sm" /> 采纳并进入生产 ({selectedTopics.length})
              </button>
            </div>
          </div>
        )}

        {/* 调整方向浮层 */}
        {showAdjustPanel && (
          <div
            className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center"
            onClick={() => setShowAdjustPanel(false)}
          >
            <div className="bg-white dark:bg-gray-800 rounded-t-2xl sm:rounded-2xl shadow-xl p-6 w-full max-w-sm"
              onClick={(e) => e.stopPropagation()}>
              <h3 className="font-display text-lg text-text-primary mb-4 flex items-center gap-2">
                <BreakerIcon name="edit" size="md" /> 调整选题方向
              </h3>
              <div className="space-y-3 mb-4">
                <div>
                  <label className="text-xs text-text-tertiary mb-1 block">赛道偏好</label>
                  <div className="flex flex-wrap gap-1">
                    {CATEGORIES.map((cat) => (
                      <button
                        key={cat.value}
                        className={`text-xs px-3 py-1.5 rounded-full transition-colors ${
                          adjustCategory === cat.value
                            ? 'bg-brand text-white'
                            : 'bg-gray-100 dark:bg-gray-700 text-text-secondary'
                        }`}
                        onClick={() => setAdjustCategory(cat.value)}
                      >
                        {cat.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="text-xs text-text-tertiary mb-1 block">内容形式偏好</label>
                  <div className="flex gap-2">
                    {FORMAT_OPTIONS.map((fmt) => (
                      <button
                        key={fmt.value}
                        className={`flex-1 text-xs px-3 py-2 rounded-lg transition-colors text-center ${
                          adjustFormat === fmt.value
                            ? 'bg-brand text-white'
                            : 'bg-gray-100 dark:bg-gray-700 text-text-secondary'
                        }`}
                        onClick={() => setAdjustFormat(fmt.value)}
                      >
                        {fmt.label}
                      </button>
                    ))}
                  </div>
                </div>
                {adjustFormat === 'video' && (
                  <div>
                    <label className="text-xs text-text-tertiary mb-1 block">视觉风格偏好</label>
                    <div className="flex gap-2">
                      {STYLE_OPTIONS.map((st) => (
                        <button
                          key={st.value}
                          className={`flex-1 text-xs px-3 py-2 rounded-lg transition-colors text-center ${
                            adjustStyle === st.value
                              ? 'bg-brand text-white'
                              : 'bg-gray-100 dark:bg-gray-700 text-text-secondary'
                          }`}
                          onClick={() => setAdjustStyle(st.value)}
                        >
                          {st.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              <div className="flex gap-2">
                <button
                  className="flex-1 py-2.5 rounded-lg text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                  onClick={() => setShowAdjustPanel(false)}
                >
                  取消
                </button>
                <button
                  className="flex-1 py-2.5 rounded-lg text-sm bg-brand text-white hover:bg-brand-light transition-colors"
                  onClick={applyAdjust}
                >
                  应用调整
                </button>
              </div>
            </div>
          </div>
        )}

        {/* 手动添加浮层 */}
        {showAddTopic && (
          <div
            className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center"
            onClick={() => setShowAddTopic(false)}
          >
            <div className="bg-white dark:bg-gray-800 rounded-t-2xl sm:rounded-2xl shadow-xl p-6 w-full max-w-sm"
              onClick={(e) => e.stopPropagation()}>
              <h3 className="font-display text-lg text-text-primary mb-4">手动添加选题</h3>
              <input
                value={newTopicKeyword}
                onChange={(e) => setNewTopicKeyword(e.target.value)}
                type="text"
                placeholder="输入选题关键词，如「AI 工具推荐」"
                className="w-full px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-600 bg-transparent text-text-primary text-sm focus:outline-none focus:ring-2 focus:ring-brand mb-4"
                onKeyUp={(e) => e.key === 'Enter' && addTopic()}
              />
              <div className="flex gap-2">
                <button
                  className="flex-1 py-2.5 rounded-lg text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                  onClick={() => setShowAddTopic(false)}
                >
                  取消
                </button>
                <button
                  className="flex-1 py-2.5 rounded-lg text-sm bg-brand text-white hover:bg-brand-light transition-colors disabled:opacity-30"
                  disabled={!newTopicKeyword.trim()}
                  onClick={addTopic}
                >
                  添加
                </button>
              </div>
            </div>
          </div>
        )}

        {/* 浮动添加按钮 */}
        {!showAddTopic && !showAdjustPanel && (
          <button
            className="fixed bottom-6 right-6 w-12 h-12 rounded-full bg-brand text-white shadow-lg hover:bg-brand-light transition-all active:scale-95 flex items-center justify-center z-30"
            title="手动添加选题"
            onClick={() => setShowAddTopic(true)}
          >
            <svg className="w-6 h-6" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m8-8H4" />
            </svg>
          </button>
        )}
      </div>
    </PageDecor>
  )
}
