import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueueStore } from '@/stores/queue'
import { useStrategyReportStore } from '@/stores/strategyReport'
import PageDecor from '@/components/PageDecor.jsx'
import BreakerIcon from '@/components/BreakerIcon.jsx'
import SkeletonLoader from '@/components/SkeletonLoader.jsx'
import LineageTrace from '@/components/LineageTrace.jsx'
import api from '@/api/client'

export default function Screen3() {
  const navigate = useNavigate()
  const queueStore = useQueueStore()
  const strategyStore = useStrategyReportStore()

  const [isLoading, setIsLoading] = useState(false)
  const [reviewData, setReviewData] = useState(null)
  const [bestPerforming, setBestPerforming] = useState(null)
  const [suggestions, setSuggestions] = useState([])
  const [showExportMenu, setShowExportMenu] = useState(false)
  const [featureFlags, setFeatureFlags] = useState({ trust_level: 'L1', flags: {} })
  const [traceVisible, setTraceVisible] = useState(false)
  const [traceSteps, setTraceSteps] = useState([])
  const [lineageVisible, setLineageVisible] = useState(false)
  const [lineageTaskId, setLineageTaskId] = useState('')
  const [lineageKeyword, setLineageKeyword] = useState('')

  const completedProductions = queueStore.completedProductions
  const allTopics = strategyStore.topics

  const styleTimeline = [
    { action: '切换到「丰富动感」风格', date: '07-15 09:30', rollback: true },
    { action: '自动维护：优化配色方案', date: '07-14 14:20', rollback: true },
    { action: '切换到「简单拼接」风格', date: '07-13 10:15', rollback: false },
    { action: '初始风格设定：丰富动感', date: '07-12 08:00', rollback: false },
  ]

  const hasUnappliedSuggestions = suggestions.some(s => !s._applied && !s._rejected)

  function formatPercent(value) {
    if (value == null) return '-'
    return (value * 100).toFixed(1) + '%'
  }

  function fmtNum(n) {
    if (n == null) return '--'
    if (n >= 10000) return (n / 10000).toFixed(1) + 'w'
    if (n >= 1000) return (n / 1000).toFixed(1) + 'k'
    return String(n)
  }

  function barColor(ratio) {
    if (ratio > 0.6) return 'bg-brand'
    if (ratio > 0.3) return 'bg-accent'
    return 'bg-gray-300 dark:bg-gray-600'
  }

  function flagLabel(key) {
    const map = {
      auto_publish: '自动发布',
      auto_next_topic: '自动选题',
      skip_checkpoint_a: '跳过 Checkpoint A',
      skip_checkpoint_b: '跳过 Checkpoint B',
      ab_test_auto_apply: 'AB测试自动应用',
      shadow_test_enabled: '影子测试',
      batch_production: '批量生产',
      auto_maintain_style: '自动维护风格',
      cost_aware_routing: '智能路由',
      llm_cache: 'LLM缓存',
      pre_llm_guard: '输入安全过滤',
      in_llm_guard: 'Prompt约束',
      trace_enabled: '全链路追踪',
    }
    return map[key] || key
  }

  function openLineage() {
    const completed = queueStore.completedProductions
    setLineageTaskId(completed.length > 0
      ? completed[completed.length - 1].task_id || completed[completed.length - 1].production_id
      : 'prod_mock_001')
    setLineageKeyword(bestPerforming?.keyword || '')
    setLineageVisible(true)
  }

  function openTrace() {
    setTraceSteps([
      { agent: 'TopicAgent 数据采集', details: ['数据源：蝉妈妈+抖音热榜（2个源，1个降级）', '决策：选择 AI工具赛道 Top 10（原因：用户赛道匹配度 0.92）'], duration: '3.2s' },
      { agent: 'ProduceAgent 生产', details: ['LLM路由：GPT-4o-mini（原因：Remotion+标准时长→低配）', '引擎：Remotion 模板渲染', 'Harness：L0✓ L1✓ L2✓ L3✓(AI味评分 0.3) L4✓'], duration: '8.5min' },
      { agent: 'ReviewAgent 复盘', details: ['归因：收藏率 3.2% → 工具价值型内容', '建议：增加清单式内容比例'], duration: '2.1s' },
      { agent: 'KnowledgeAgent 知识沉淀', details: ['写入知识库：AI工具赛道·清单式·高收藏率', '经验类型：review_feedback'], duration: '0.8s' },
      { agent: 'ScheduleAgent 排期', details: ['平台：小红书', '时段：周三 20:00-22:00（高流量段）'], duration: '1.0s' },
    ])
    setTraceVisible(true)
  }

  function applySuggestion(idx) {
    setSuggestions(prev => prev.map((s, i) => i === idx ? { ...s, _applied: true } : s))
  }

  function rejectSuggestion(idx) {
    setSuggestions(prev => prev.map((s, i) => i === idx ? { ...s, _rejected: true } : s))
  }

  function applyAllSuggestions() {
    setSuggestions(prev => prev.map(s => (!s._applied && !s._rejected) ? { ...s, _applied: true } : s))
  }

  function rollbackToStyle(evt) {
    // toast
  }

  function exportReport(format) {
    setShowExportMenu(false)
  }

  // Mock data generators
  function generateMockReview() {
    const sampleTopics = completedProductions.length >= 3
      ? completedProductions.map(c => ({ keyword: c.topic_keyword || c.topic_id, score: 70 + Math.random() * 25 }))
      : allTopics.slice(0, 6).map(t => ({ keyword: t.keyword, score: t.score || 50 }))

    const catMap = {}
    sampleTopics.forEach(t => {
      const cat = t.category || 'other'
      if (!catMap[cat]) catMap[cat] = { count: 0, scoreSum: 0 }
      catMap[cat].count++
      catMap[cat].scoreSum += t.score || 50
    })
    const catBreakdown = Object.entries(catMap).map(([name, data]) => ({
      name, count: data.count, score: data.scoreSum / data.count, ratio: data.count / sampleTopics.length,
    })).sort((a, b) => b.count - a.count)

    return {
      total_published: sampleTopics.length,
      avg_play_rate: 0.2 + Math.random() * 0.2,
      avg_engagement: 0.04 + Math.random() * 0.05,
      best_category: catBreakdown[0]?.name || '-',
      category_breakdown: catBreakdown,
      attribution: `本周共发布 ${sampleTopics.length} 条内容。`,
    }
  }

  function generateMockSuggestions(review) {
    const cats = review.category_breakdown
    const best = cats[0]
    const suggs = []
    if (best) suggs.push({ content: `重点投入「${best.name}」类目`, reason: `本周 ${best.count} 条内容平均评分 ${best.score?.toFixed(0)}` })
    if (review.avg_play_rate < 0.25) suggs.push({ content: '优化标题和封面设计', reason: '当前平均播放率偏低' })
    suggs.push({ content: '尝试「对比评测」型内容', reason: '数据显示该类内容互动率普遍高于其他类型' })
    return suggs.slice(0, 4)
  }

  async function loadReviewData() {
    setIsLoading(true)
    try {
      const mockReview = generateMockReview()
      setReviewData(mockReview)
      setSuggestions(generateMockSuggestions(mockReview))
      const bestTopic = allTopics[0] || { keyword: 'AI工具推荐', score: 85 }
      setBestPerforming({
        keyword: bestTopic.keyword,
        score: bestTopic.score,
        play_rate: 0.32,
        engagement: 0.06,
        plays: 28000,
        insight: '高播放率表明此类内容受众广泛，建议继续深耕该方向。',
      })
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    loadReviewData()
    api.get('/reviews/feature-flags', { params: { user_id: 'default' } }).then((data) => {
      setFeatureFlags(data || { trust_level: 'L1', flags: {} })
    }).catch(() => {
      setFeatureFlags({ trust_level: 'L1', flags: { auto_publish: false, batch_production: true } })
    })
  }, [])

  return (
    <PageDecor className="screen-3" data-page="reviews">
      <div className="min-h-screen px-4 pt-12 pb-24 max-w-lg mx-auto lg:max-w-4xl lg:px-8">
        <header className="mb-6">
          <div className="flex items-center justify-between gap-3">
            <div className="ui-title-bar mb-0 flex-1">
              <div>
                <h1 className="ui-title" style={{ background: 'linear-gradient(180deg, #4F46E5, #818CF8)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
                  复盘看结果
                </h1>
                <p className="ui-subtitle">数据驱动，持续优化</p>
              </div>
            </div>
            <div className="relative shrink-0">
              <button className="ui-btn-ghost text-xs px-3 py-1.5" onClick={() => setShowExportMenu(!showExportMenu)}>
                导出 ▼
              </button>
              {showExportMenu && (
                <div className="absolute right-0 top-full mt-1 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-100 dark:border-gray-700 overflow-hidden z-20 min-w-[120px]">
                  <button className="w-full px-4 py-2 text-xs text-text-primary hover:bg-gray-50 dark:hover:bg-gray-700 text-left flex items-center gap-2"
                    onClick={() => exportReport('pdf')}><BreakerIcon name="file" size="xs" /> 导出 PDF</button>
                  <button className="w-full px-4 py-2 text-xs text-text-primary hover:bg-gray-50 dark:hover:bg-gray-700 text-left flex items-center gap-2"
                    onClick={() => exportReport('excel')}><BreakerIcon name="chart" size="xs" /> 导出 Excel</button>
                </div>
              )}
            </div>
          </div>
        </header>

        {isLoading && (
          <div className="space-y-4">
            <SkeletonLoader variant="card" />
            <SkeletonLoader variant="card" />
          </div>
        )}

        {!isLoading && reviewData && (
          <>
            {/* 核心指标 */}
            <div className="ui-card overflow-hidden mb-6">
              <div className="grid grid-cols-2 divide-x divide-y divide-gray-100 dark:divide-white/10">
                <div className="p-5 text-center">
                  <p className="ui-stat">{reviewData.total_published || 0}</p>
                  <p className="text-xs font-medium text-text-secondary mt-1.5">已发布</p>
                </div>
                <div className="p-5 text-center">
                  <p className="ui-stat">{formatPercent(reviewData.avg_play_rate)}</p>
                  <p className="text-xs font-medium text-text-secondary mt-1.5">平均播放率</p>
                </div>
                <div className="p-5 text-center">
                  <p className="ui-stat" style={{ background: 'linear-gradient(135deg, #059669, #34D399)', WebkitBackgroundClip: 'text' }}>{formatPercent(reviewData.avg_engagement)}</p>
                  <p className="text-xs font-medium text-text-secondary mt-1.5">平均互动率</p>
                </div>
                <div className="p-5 text-center">
                  <p className="ui-stat" style={{ background: 'linear-gradient(135deg, #D97706, #FBBF24)', WebkitBackgroundClip: 'text' }}>{reviewData.best_category || '-'}</p>
                  <p className="text-xs font-medium text-text-secondary mt-1.5">最佳类目</p>
                </div>
              </div>
            </div>

            {/* 品类表现 */}
            {reviewData.category_breakdown?.length > 0 && (
              <div className="mb-6">
                <h2 className="text-sm font-bold text-text-primary tracking-wide mb-3 flex items-center gap-2">
                  <span className="w-1.5 h-4 rounded-full" style={{ background: 'var(--page-accent)' }}></span>
                  品类表现
                </h2>
                <div className="ui-card overflow-hidden">
                  {reviewData.category_breakdown.map((cat, idx) => (
                    <div key={cat.name} className="px-4 py-3.5 border-t border-gray-100 dark:border-white/10 first:border-t-0">
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="text-sm font-semibold text-text-primary">{cat.name}</span>
                        <span className="text-xs font-medium text-text-secondary">{cat.count} 条 · 平均 {cat.score?.toFixed(0)}分</span>
                      </div>
                      <div className="w-full h-2 bg-gray-100 dark:bg-white/10 rounded-full overflow-hidden">
                        <div className={`h-full rounded-full transition-all duration-500 ${barColor(cat.ratio)}`} style={{ width: `${(cat.ratio || 0) * 100}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 最火选题 */}
            {bestPerforming && (
              <div className="mb-6">
                <h2 className="text-sm font-bold text-text-primary tracking-wide mb-3 flex items-center gap-2">
                  <span className="w-1.5 h-4 rounded-full" style={{ background: 'var(--page-accent)' }}></span>
                  最火选题
                </h2>
                <div className="ui-card p-4">
                  <div className="flex items-center gap-2 mb-2">
                    {bestPerforming.score && <span className="text-xs font-bold px-1.5 py-0.5 rounded bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400">{bestPerforming.score}分</span>}
                    <h3 className="font-display text-base text-text-primary">{bestPerforming.keyword}</h3>
                  </div>
                  <div className="grid grid-cols-3 gap-2 mb-2 text-center">
                    <div><div className="text-sm font-semibold text-success">{formatPercent(bestPerforming.play_rate)}</div><div className="text-[10px] text-text-tertiary">播放率</div></div>
                    <div><div className="text-sm font-semibold text-accent">{formatPercent(bestPerforming.engagement)}</div><div className="text-[10px] text-text-tertiary">互动率</div></div>
                    <div><div className="text-sm font-semibold text-text-primary">{fmtNum(bestPerforming.plays)}</div><div className="text-[10px] text-text-tertiary">播放量</div></div>
                  </div>
                  {bestPerforming.insight && <p className="text-xs text-text-secondary bg-gray-50 dark:bg-gray-750 rounded-lg p-2">{bestPerforming.insight}</p>}
                  <button className="mt-3 w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-gray-50 dark:bg-gray-750 text-xs text-text-secondary hover:bg-gray-100 dark:hover:bg-gray-700 hover:text-brand transition-all"
                    onClick={openLineage}>
                    <BreakerIcon name="link" size="xs" /> 生产溯源 → 数据源 · 脚本版本 · 渲染引擎
                  </button>
                  <button className="mt-2 w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-brand/5 text-xs text-brand hover:bg-brand/10 transition-all"
                    onClick={openTrace}>
                    <BreakerIcon name="link" size="xs" /> 全链路追踪 → 5个Agent参与 · 4个决策点
                  </button>
                </div>
              </div>
            )}

            {/* 下周建议 */}
            {suggestions.length > 0 && (
              <div className="mb-6">
                <h2 className="text-sm font-medium text-text-secondary uppercase tracking-wide mb-3">下周建议</h2>
                <div className="space-y-2">
                  {suggestions.map((s, i) => (
                    <div key={i} className="ui-card p-3">
                      <div className="flex items-start gap-3">
                        <span className={`text-xs font-bold w-5 h-5 flex items-center justify-center rounded-full shrink-0 ${
                          s._applied ? 'bg-green-100 text-green-600' : i === 0 ? 'bg-brand text-white' : 'bg-gray-100 dark:bg-gray-700 text-text-secondary'
                        }`}>
                          {s._applied ? <BreakerIcon name="check" size="xs" /> : i + 1}
                        </span>
                        <div className="flex-1 min-w-0">
                          <p className={`text-sm text-text-primary ${s._rejected ? 'line-through opacity-50' : ''}`}>{s.content}</p>
                          {s.reason && <p className="text-xs text-text-tertiary mt-1">{s.reason}</p>}
                        </div>
                        {!s._applied && !s._rejected && (
                          <div className="flex items-center gap-1 shrink-0">
                            <button className="text-xs px-2 py-1 rounded bg-green-50 dark:bg-green-900/20 text-green-600 hover:bg-green-100 transition-colors"
                              onClick={() => applySuggestion(i)}><BreakerIcon name="check" size="xs" /> 应用</button>
                            <button className="text-xs px-2 py-1 rounded bg-gray-50 dark:bg-gray-700 text-text-tertiary hover:bg-gray-100 transition-colors"
                              onClick={() => rejectSuggestion(i)}><BreakerIcon name="x" size="xs" /></button>
                          </div>
                        )}
                        {s._applied && <span className="text-[10px] text-green-500 shrink-0">已应用</span>}
                        {s._rejected && <span className="text-[10px] text-text-tertiary shrink-0">已拒绝</span>}
                      </div>
                    </div>
                  ))}
                </div>
                {hasUnappliedSuggestions && (
                  <button className="mt-3 w-full py-2.5 rounded-xl bg-brand text-white text-sm font-medium hover:bg-brand-light transition-colors"
                    onClick={applyAllSuggestions}>一键应用到下周</button>
                )}
              </div>
            )}

            {/* 风格时间线 */}
            <div className="mb-6">
              <h2 className="text-sm font-medium text-text-secondary uppercase tracking-wide mb-3 flex items-center gap-1.5"><BreakerIcon name="scroll" size="sm" /> 风格时间线</h2>
              <div className="ui-card p-4">
                <div className="space-y-3">
                  {styleTimeline.map((evt, i) => (
                    <div key={i} className="flex items-start gap-3 relative">
                      <div className={`w-2.5 h-2.5 rounded-full mt-1.5 shrink-0 ${i === 0 ? 'bg-brand' : 'bg-gray-300 dark:bg-gray-600'}`} />
                      {i < styleTimeline.length - 1 && <div className="absolute left-[5px] top-4 w-0.5 h-6 bg-gray-200 dark:bg-gray-700" />}
                      <div className="flex-1 min-w-0">
                        <p className="text-xs text-text-primary">{evt.action}</p>
                        <p className="text-[10px] text-text-tertiary">{evt.date}</p>
                      </div>
                      {evt.rollback && <button className="text-[10px] text-brand hover:underline shrink-0" onClick={() => rollbackToStyle(evt)}>一键回滚</button>}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* 功能权限 */}
            <div className="mb-6">
              <h2 className="text-sm font-medium text-text-secondary uppercase tracking-wide mb-3 flex items-center gap-1.5"><BreakerIcon name="settings" size="sm" /> 功能权限</h2>
              <div className="ui-card p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs text-text-secondary">信任等级</span>
                  <span className="text-xs font-medium text-brand">{featureFlags.trust_level || 'L1'}</span>
                </div>
                <div className="space-y-1.5">
                  {Object.entries(featureFlags.flags).map(([key, val]) => (
                    <div key={key} className="flex items-center justify-between">
                      <span className="text-xs text-text-tertiary">{flagLabel(key)}</span>
                      <span className={`text-xs inline-flex items-center gap-1 ${val ? 'text-green-500' : 'text-gray-400'}`}>
                        <BreakerIcon name={val ? 'check' : 'x'} size="xs" />
                        {val ? '已开启' : '未开启'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </>
        )}

        {/* 空状态 */}
        {!reviewData && !isLoading && (
          <div className="text-center py-20">
            <p className="text-text-tertiary text-sm mb-2">复盘数据还不够</p>
            <p className="text-text-tertiary text-xs">至少发布 3 条内容后才能生成周报</p>
            <button className="mt-4 px-5 py-2.5 rounded-xl bg-brand text-white text-sm font-medium hover:bg-brand-light transition-colors"
              onClick={() => navigate('/topics')}>去选题</button>
          </div>
        )}

        <LineageTrace visible={lineageVisible} taskId={lineageTaskId} topicKeyword={lineageKeyword} onClose={() => setLineageVisible(false)} />

        {traceVisible && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center" onClick={() => setTraceVisible(false)}>
            <div className="bg-white dark:bg-gray-800 rounded-t-2xl sm:rounded-2xl shadow-xl p-6 w-full max-w-sm max-h-[80vh] overflow-y-auto" onClick={e => e.stopPropagation()}>
              <h3 className="font-display text-lg text-text-primary mb-4 flex items-center gap-2"><BreakerIcon name="link" size="md" /> 全链路追踪</h3>
              <div className="space-y-4">
                {traceSteps.map((step, i) => (
                  <div key={i}>
                    <div className="flex items-center gap-2 mb-1">
                      <span className="text-xs font-bold text-brand">Step {i + 1}</span>
                      <span className="text-sm font-medium text-text-primary">{step.agent}</span>
                    </div>
                    <div className="ml-4 space-y-1 text-xs border-l-2 border-brand/20 pl-3">
                      {step.details.map((detail, j) => <div key={j} className="text-text-secondary">{detail}</div>)}
                      <div className="text-text-tertiary">耗时：{step.duration}</div>
                    </div>
                  </div>
                ))}
              </div>
              <button className="w-full mt-4 py-2.5 rounded-lg text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors" onClick={() => setTraceVisible(false)}>关闭</button>
            </div>
          </div>
        )}
      </div>
    </PageDecor>
  )
}
