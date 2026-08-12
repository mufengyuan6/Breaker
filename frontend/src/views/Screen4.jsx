import { useState, useEffect, useMemo, useCallback } from 'react'
import PageDecor from '@/components/PageDecor'
import BreakerIcon from '@/components/BreakerIcon'
import SkeletonLoader from '@/components/SkeletonLoader'
import PenetrationTip from '@/components/PenetrationTip'
import api from '@/api/client'
import { useToast } from '@/hooks/useToast'

const statusFilters = [
  { value: 'all', label: '全部', count: null },
  { value: 'published', label: '已发布', count: null },
  { value: 'draft', label: '草稿', count: null },
  { value: 'scheduled', label: '已排期', count: null },
  { value: 'failed', label: '失败', count: null },
]

const platforms = [
  { value: 'douyin', label: '抖音' },
  { value: 'xiaohongshu', label: '小红书' },
  { value: 'bilibili', label: 'B站' },
]

const metricsItems = [
  { key: 'plays', label: '播放' },
  { key: 'likes', label: '点赞' },
  { key: 'shares', label: '分享' },
]

const emptyMessages = {
  all: '还没有作品，去选题页选个主题开始吧！',
  published: '暂无已发布作品',
  draft: '暂无草稿',
  scheduled: '暂无待发布作品',
  failed: '暂无失败记录，一切顺利',
}

function formatNum(n) {
  if (!n) return '0'
  return n > 9999 ? `${(n / 10000).toFixed(1)}万` : n.toLocaleString()
}

function statusLabel(status) {
  const map = { published: '已发布', draft: '草稿', scheduled: '已排期', failed: '失败', queued: '队列中' }
  return map[status] || status
}

function statusBadgeClass(status) {
  const map = {
    published: 'bg-success/10 text-success',
    draft: 'bg-gray-100 dark:bg-gray-700 text-text-secondary',
    scheduled: 'bg-warning/10 text-warning',
    failed: 'bg-error/10 text-error',
  }
  return map[status] || 'bg-gray-100 text-text-secondary'
}

export default function Screen4() {
  const toast = useToast()

  // ===== 状态筛选 =====
  const [activeFilter, setActiveFilter] = useState('all')
  const [filters, setFilters] = useState(statusFilters)

  // ===== 作品数据 =====
  const [works, setWorks] = useState([])
  const [isLoading, setIsLoading] = useState(true)

  const filteredWorks = useMemo(() => {
    if (activeFilter === 'all') return works
    return works.filter(w => w.status === activeFilter)
  }, [works, activeFilter])

  const emptyMessage = emptyMessages[activeFilter] || '暂无数据'

  // ===== 排期 =====
  const [showSchedule, setShowSchedule] = useState(false)
  const [scheduleWork, setScheduleWork] = useState(null)
  const [schedulePlatform, setSchedulePlatform] = useState('douyin')
  const [scheduleTime, setScheduleTime] = useState('')
  const [isScheduling, setIsScheduling] = useState(false)

  // ===== 作品详情 =====
  const [showDetail, setShowDetail] = useState(false)
  const [detailWork, setDetailWork] = useState(null)

  // ===== 渗透提示 =====
  const [penetrationData, setPenetrationData] = useState(null)

  // ===== 方法 =====
  const loadWorks = useCallback(async () => {
    try {
      const res = await api.get('/works', { params: { user_id: 'demo_user' } })
      const worksData = res.works || []
      setWorks(worksData)
      // 更新计数
      const counts = {}
      worksData.forEach(w => { counts[w.status] = (counts[w.status] || 0) + 1 })
      setFilters(prev => prev.map(f => ({
        ...f,
        count: f.value === 'all' ? worksData.length : (counts[f.value] || 0),
      })))
    } catch {
      toast.error('加载作品失败')
    } finally {
      setIsLoading(false)
    }
  }, [toast])

  const openDetail = useCallback((work) => {
    setDetailWork(work)
    setShowDetail(true)
  }, [])

  const openSchedule = useCallback((work) => {
    setScheduleWork(work)
    // 默认明天 20:00
    const tomorrow = new Date()
    tomorrow.setDate(tomorrow.getDate() + 1)
    tomorrow.setHours(20, 0, 0, 0)
    setScheduleTime(tomorrow.toISOString().slice(0, 16))
    setShowSchedule(true)
  }, [])

  const doSchedule = useCallback(async () => {
    if (!scheduleWork || !scheduleTime) return
    setIsScheduling(true)
    try {
      await api.post(`/works/${scheduleWork.id}/schedule`, {
        scheduled_at: scheduleTime,
        platform: schedulePlatform,
        user_id: 'demo_user',
      })
      toast.success(`「${scheduleWork.title}」已排期`)
      setShowSchedule(false)
      loadWorks()
    } catch {
      toast.error('排期失败')
    } finally {
      setIsScheduling(false)
    }
  }, [scheduleWork, scheduleTime, schedulePlatform, toast, loadWorks])

  const loadPenetration = useCallback(async () => {
    try {
      const res = await api.get('/penetration/platform', { params: { user_id: 'demo_user' } })
      if (res?.content && res.trigger_state !== 'none') {
        setPenetrationData({
          content: res.content,
          options: res.options || [],
          state: res.trigger_state || 'recommend',
          type: 'platform',
        })
      }
    } catch { /* silent */ }
  }, [])

  const handlePenetration = useCallback((opt) => {
    toast.success(opt.action === 'adopt' ? `已采纳：${opt.value || opt.label}` : '已忽略')
    setPenetrationData(null)
  }, [toast])

  // ===== 生命周期 =====
  useEffect(() => {
    loadWorks()
    const timer = setTimeout(loadPenetration, 3000)
    return () => clearTimeout(timer)
  }, [loadWorks, loadPenetration])

  return (
    <PageDecor className="screen-4" data-page="works">
      <div className="min-h-screen px-4 pt-12 pb-20 max-w-lg mx-auto lg:max-w-4xl lg:px-8">
        <div className="ui-title-bar">
          <h1 className="ui-title" style={{ background: 'linear-gradient(180deg, #059669, #34D399)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>我的作品</h1>
        </div>

        {/* 状态筛选栏 */}
        <div className="flex gap-2 mb-5 overflow-x-auto pb-1">
          {filters.map(f => (
            <button
              key={f.value}
              type="button"
              className={`ui-chip ${activeFilter === f.value ? 'is-active' : ''}`}
              onClick={() => setActiveFilter(f.value)}
            >
              {f.label}
              {f.count !== null && f.count !== undefined && (
                <span className="opacity-80 ml-1">{f.count}</span>
              )}
            </button>
          ))}
        </div>

        {/* 加载态 */}
        {isLoading && <SkeletonLoader count={3} />}

        {/* 空状态 */}
        {!isLoading && filteredWorks.length === 0 && (
          <div className="text-center py-16">
            <div className="mb-3 flex justify-center"><BreakerIcon name="inbox" size="2xl" className="opacity-30 text-brand" /></div>
            <p className="text-text-secondary text-sm">{emptyMessage}</p>
          </div>
        )}

        {/* 作品列表 */}
        {!isLoading && filteredWorks.length > 0 && (
          <div className="space-y-3">
            {filteredWorks.map((work, index) => (
              <div
                key={work.id}
                style={{ transitionDelay: `${index * 60}ms` }}
                className="ui-card p-4 cursor-pointer active:scale-[0.98] transition-transform"
                onClick={() => openDetail(work)}
              >
                <div className="flex items-start gap-3">
                  {/* 缩略图 */}
                  <div className="w-16 h-16 rounded-xl bg-gray-200 dark:bg-gray-700 flex-shrink-0 overflow-hidden">
                    {work.thumbnail_url ? (
                      <img src={work.thumbnail_url} className="w-full h-full object-cover" alt="" />
                    ) : (
                      <span className="flex items-center justify-center w-full h-full text-2xl opacity-30 text-text-tertiary"><BreakerIcon name="film" size="2xl" /></span>
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <h3 className="text-sm font-semibold text-text-primary line-clamp-2">{work.title}</h3>
                    <p className="text-xs text-text-tertiary mt-0.5">{work.topic_keyword}</p>
                    <div className="flex items-center gap-2 mt-1.5">
                      <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${statusBadgeClass(work.status)}`}>
                        {statusLabel(work.status)}
                      </span>
                      {work.platform && <span className="text-[10px] text-text-tertiary">@{work.platform}</span>}
                    </div>
                  </div>
                </div>

                {/* 关键指标（已发布） */}
                {work.status === 'published' && work.metrics && (
                  <div className="flex gap-4 mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
                    <div className="text-center flex-1">
                      <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.plays)}</div>
                      <div className="text-[10px] text-text-tertiary">播放</div>
                    </div>
                    <div className="text-center flex-1">
                      <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.likes)}</div>
                      <div className="text-[10px] text-text-tertiary">点赞</div>
                    </div>
                    <div className="text-center flex-1">
                      <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.shares || work.metrics.sharing)}</div>
                      <div className="text-[10px] text-text-tertiary">分享</div>
                    </div>
                  </div>
                )}

                {/* 排期按钮 (draft) */}
                {work.status === 'draft' && (
                  <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
                    <button
                      className="ui-btn-primary w-full py-2.5 text-sm flex items-center justify-center gap-1.5"
                      onClick={(e) => { e.stopPropagation(); openSchedule(work) }}
                    ><BreakerIcon name="calendar" size="sm" /> 排期发布</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* 排期浮层 */}
        {showSchedule && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center">
            <div className="bg-white dark:bg-gray-800 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-sm p-6 pb-10 shadow-xl">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-base font-bold text-text-primary">排期发布</h3>
                <button className="text-text-tertiary hover:text-text-secondary text-lg leading-none" onClick={() => setShowSchedule(false)}>&times;</button>
              </div>
              {/* 作品信息 */}
              <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3 mb-4">
                <p className="text-sm font-medium text-text-primary">{scheduleWork?.title}</p>
                <p className="text-xs text-text-tertiary mt-0.5">{scheduleWork?.topic_keyword}</p>
              </div>
              {/* 平台选择 */}
              <label className="block text-xs font-medium text-text-secondary mb-1">发布平台</label>
              <div className="flex gap-2 mb-4">
                {platforms.map(p => (
                  <button
                    key={p.value}
                    className={`flex-1 py-2 rounded-xl text-xs font-medium border transition-colors ${
                      schedulePlatform === p.value
                        ? 'border-brand bg-brand/10 text-brand'
                        : 'border-gray-200 dark:border-gray-600 text-text-secondary'
                    }`}
                    onClick={() => setSchedulePlatform(p.value)}
                  >{p.label}</button>
                ))}
              </div>
              {/* 时间选择 */}
              <label className="block text-xs font-medium text-text-secondary mb-1">发布时间</label>
              <input
                value={scheduleTime}
                onChange={e => setScheduleTime(e.target.value)}
                type="datetime-local"
                className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-4"
              />
              {/* 确认 */}
              <button
                className="w-full py-3 rounded-xl bg-brand text-white text-sm font-semibold hover:brightness-110 transition-colors disabled:opacity-50"
                disabled={isScheduling}
                onClick={doSchedule}
              >{isScheduling ? '排期中...' : '确认排期'}</button>
            </div>
          </div>
        )}

        {/* 作品详情浮层 */}
        {showDetail && detailWork && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center">
            <div className="bg-white dark:bg-gray-800 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-md p-6 pb-10 shadow-xl max-h-[85vh] overflow-y-auto">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-base font-bold text-text-primary">作品详情</h3>
                <button className="text-text-tertiary hover:text-text-secondary text-lg leading-none" onClick={() => setShowDetail(false)}>&times;</button>
              </div>

              {/* 封面大图 */}
              <div className="aspect-video rounded-xl bg-gray-200 dark:bg-gray-700 overflow-hidden mb-4">
                {detailWork.thumbnail_url ? (
                  <img src={detailWork.thumbnail_url} className="w-full h-full object-cover" alt="" />
                ) : (
                  <span className="flex items-center justify-center w-full h-full text-4xl opacity-30 text-text-tertiary"><BreakerIcon name="film" size="2xl" /></span>
                )}
              </div>

              {/* Meta */}
              <div className="space-y-3 mb-4">
                <div>
                  <h2 className="text-lg font-bold text-text-primary">{detailWork.title}</h2>
                  <p className="text-sm text-text-tertiary mt-0.5">{detailWork.topic_keyword}</p>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5">
                    <span className="text-text-tertiary">状态</span>
                    <p className="font-semibold text-text-primary mt-0.5">{statusLabel(detailWork.status)}</p>
                  </div>
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5">
                    <span className="text-text-tertiary">平台</span>
                    <p className="font-semibold text-text-primary mt-0.5">{detailWork.platform || '未指定'}</p>
                  </div>
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5">
                    <span className="text-text-tertiary">创建时间</span>
                    <p className="font-semibold text-text-primary mt-0.5">{detailWork.created_at?.slice(0,10) || '-'}</p>
                  </div>
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5">
                    <span className="text-text-tertiary">时长</span>
                    <p className="font-semibold text-text-primary mt-0.5">{detailWork.duration ? detailWork.duration + 's' : '-'}</p>
                  </div>
                </div>

                {/* 生产阶段标记 */}
                {detailWork.produce_stages && (
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3">
                    <span className="text-xs text-text-tertiary">生产阶段</span>
                    <div className="flex gap-1.5 mt-1.5 flex-wrap">
                      {detailWork.produce_stages.map(s => (
                        <span key={s} className="text-[10px] px-2 py-0.5 rounded-full bg-brand/10 text-brand font-medium">{s}</span>
                      ))}
                    </div>
                  </div>
                )}

                {/* 资产溯源 */}
                {detailWork.asset_lineage?.length > 0 && (
                  <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3">
                    <span className="text-xs text-text-tertiary">资产溯源</span>
                    <div className="text-[10px] text-text-secondary mt-1 space-y-0.5">
                      {detailWork.asset_lineage.map(asset => (
                        <div key={asset.id}>
                          <span className="text-text-tertiary">{asset.type}:</span> {asset.origin || asset.id}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* 发布数据 */}
                {detailWork.status === 'published' && detailWork.metrics && (
                  <div className="flex gap-3">
                    {metricsItems.map(m => (
                      <div key={m.key} className="flex-1 bg-gray-50 dark:bg-gray-700 rounded-xl p-2.5 text-center">
                        <div className="text-base font-bold text-text-primary">{formatNum(detailWork.metrics[m.key] ?? detailWork.metrics.sharing)}</div>
                        <div className="text-[10px] text-text-tertiary">{m.label}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* 操作按钮 */}
              <div className="flex gap-2">
                {detailWork.status === 'draft' && (
                  <button
                    className="flex-1 py-2.5 rounded-xl bg-brand text-white text-sm font-semibold hover:brightness-110 transition-colors"
                    onClick={() => { openSchedule(detailWork); setShowDetail(false) }}
                  ><BreakerIcon name="calendar" size="sm" /> 排期发布</button>
                )}
                {detailWork.video_url && (
                  <button
                    className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-600 text-sm font-medium text-text-secondary hover:text-brand transition-colors"
                    onClick={() => window.open(detailWork.video_url, '_blank')}
                  ><BreakerIcon name="play" size="sm" /> 预览视频</button>
                )}
              </div>
            </div>
          </div>
        )}

        {/* 渗透提示 */}
        <PenetrationTip
          data={penetrationData}
          visible={!!penetrationData}
          position="bottom"
          onAction={handlePenetration}
          onDismiss={() => setPenetrationData(null)}
        />
      </div>
    </PageDecor>
  )
}
