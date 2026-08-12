import { useState, useMemo, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useFavoritesStore } from '@/stores/favorites'
import { useQueueStore } from '@/stores/queue'
import PageDecor from '@/components/PageDecor'
import BreakerIcon from '@/components/BreakerIcon'
import { useToast } from '@/hooks/useToast'

const sortOptions = [
  { value: 'added', label: '收藏时间' },
  { value: 'score', label: '评分' },
  { value: 'likes', label: '点赞' },
  { value: 'comments', label: '评论' },
  { value: 'shares', label: '转发' },
  { value: 'total', label: '总量' },
]

function scoreBadge(score) {
  score = score || 0
  if (score >= 85) return 'bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400'
  if (score >= 70) return 'bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400'
  return 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400'
}

function trendLabel(trend) {
  const map = { rising: '上升', falling: '下降', stable: '稳定' }
  return map[trend] || trend
}

function trendIcon(trend) {
  const m = { rising: 'arrow-up', falling: 'arrow-down', stable: 'minus' }
  return m[trend] || 'minus'
}

function fmt(n) {
  if (n == null) return '--'
  if (n >= 10000) return (n / 10000).toFixed(1) + 'w'
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k'
  return String(n)
}

export default function Favorites() {
  const navigate = useNavigate()
  const favStore = useFavoritesStore()
  const queueStore = useQueueStore()
  const toast = useToast()

  const [showSort, setShowSort] = useState(false)
  const [showClearConfirm, setShowClearConfirm] = useState(false)

  const favCount = favStore.favCount
  const filteredFavorites = favStore.filteredFavorites
  const filterCategory = favStore.filterCategory
  const sortKey = favStore.sortKey
  const sortDir = favStore.sortDir

  const filterOptions = useMemo(() => {
    const opts = [{ value: 'all', label: '全部' }]
    favStore.categories.forEach(cat => {
      opts.push({ value: cat, label: cat })
    })
    return opts
  }, [favStore.categories])

  const sortLabel = useMemo(() => {
    return sortOptions.find(o => o.value === sortKey)?.label || '排序'
  }, [sortKey])

  const onSort = useCallback((key) => {
    if (sortKey === key) {
      favStore.setSort(key, sortDir === 'desc' ? 'asc' : 'desc')
    } else {
      favStore.setSort(key, 'desc')
    }
    setShowSort(false)
  }, [sortKey, sortDir, favStore])

  const startOne = useCallback((topic) => {
    queueStore.addToQueue({
      id: topic.topic_id,
      topic_id: topic.topic_id,
      topic_keyword: topic.keyword,
      status: 'queued',
      progress: 0,
    })
    toast.success(`「${topic.keyword}」已加入生产队列`)
    navigate('/production')
  }, [queueStore, toast, navigate])

  const confirmClear = useCallback(() => {
    setShowClearConfirm(true)
  }, [])

  const doClear = useCallback(() => {
    favStore.clearAll()
    setShowClearConfirm(false)
    toast.info('收藏夹已清空')
  }, [favStore, toast])

  return (
    <PageDecor className="screen-fav" data-page="topics">
      <div className="min-h-screen px-4 pt-12 pb-24 max-w-lg mx-auto lg:max-w-4xl lg:px-8">
        <header className="mb-6">
          <div className="ui-title-bar mb-1">
            <h1 className="ui-title" style={{ background: 'linear-gradient(180deg, #4F46E5, #818CF8)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>收藏夹</h1>
          </div>
          <p className="ui-subtitle">
            {favCount > 0 ? `已收藏 ${favCount} 个选题` : '还没有收藏任何选题'}
          </p>
        </header>

        {/* 筛选 + 排序工具栏 */}
        {favCount > 0 && (
          <div className="flex items-center gap-2 mb-4 flex-wrap">
            {/* 分类筛选 */}
            <div className="flex items-center gap-1.5 flex-1 overflow-x-auto pb-1">
              {filterOptions.map(cat => (
                <button key={cat.value} type="button"
                  className={`ui-chip ${filterCategory === cat.value ? 'is-active' : ''}`}
                  onClick={() => favStore.setFilter(cat.value)}
                >{cat.label}</button>
              ))}
            </div>
            {/* 排序 */}
            <div className="relative">
              <button className="text-xs px-2.5 py-1 rounded-full bg-gray-100 dark:bg-gray-700 text-text-secondary hover:bg-gray-200 dark:hover:bg-gray-600 flex items-center gap-1 transition-colors shrink-0"
                onClick={() => setShowSort(!showSort)}
              >
                {sortLabel} <BreakerIcon name={sortDir === 'desc' ? 'arrow-down' : 'arrow-up'} size="xs" />
              </button>
              {showSort && (
                <div className="absolute right-0 top-8 z-20 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-100 dark:border-gray-700 p-2 min-w-[120px] text-xs">
                  {sortOptions.map(opt => (
                    <div key={opt.value}
                      className={`px-2 py-1.5 rounded cursor-pointer transition-colors flex items-center justify-between ${
                        sortKey === opt.value ? '' : 'text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700'
                      }`}
                      style={sortKey === opt.value ? { background: 'var(--page-accent-bg)', color: 'var(--page-accent)' } : undefined}
                      onClick={() => onSort(opt.value)}
                    >
                      {opt.label}
                      {sortKey === opt.value && <BreakerIcon name="check" size="xs" />}
                    </div>
                  ))}
                  <hr className="border-gray-100 dark:border-gray-700 my-1" />
                  <div className="flex gap-1">
                    <button className={`flex-1 py-1 rounded text-center transition-colors ${sortDir === 'desc' ? 'bg-brand text-white' : 'text-text-secondary hover:bg-gray-50'}`}
                      onClick={() => favStore.setSort(sortKey, 'desc')}>降序</button>
                    <button className={`flex-1 py-1 rounded text-center transition-colors ${sortDir === 'asc' ? 'bg-brand text-white' : 'text-text-secondary hover:bg-gray-50'}`}
                      onClick={() => favStore.setSort(sortKey, 'asc')}>升序</button>
                  </div>
                </div>
              )}
            </div>
            {/* 清空 */}
            {favCount > 0 && (
              <button className="text-xs px-2 py-1 rounded-full text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors shrink-0"
                onClick={confirmClear}>清空</button>
            )}
          </div>
        )}

        {/* 关闭排序浮层 */}
        {showSort && <div className="fixed inset-0 z-10" onClick={() => setShowSort(false)} />}

        {/* 空状态 */}
        {favCount === 0 && (
          <div className="text-center py-20">
            <div className="text-5xl mb-4 text-accent"><BreakerIcon name="star" size="2xl" /></div>
            <p className="text-text-tertiary text-sm mb-4">收藏夹空空如也</p>
            <button className="px-5 py-2.5 rounded-xl bg-brand text-white text-sm font-medium hover:bg-brand-light transition-colors"
              onClick={() => navigate('/topics')}>去选题</button>
          </div>
        )}

        {/* 收藏列表 */}
        {favCount > 0 && (
          <div className="space-y-3">
            {filteredFavorites.map((topic, idx) => (
              <div key={topic.topic_id} className="fav-item bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 shadow-sm overflow-hidden transition-all duration-200 hover:shadow-md">
                {/* 排序手柄 */}
                <div className="flex items-stretch">
                  <div className="flex flex-col items-center justify-center gap-0.5 px-1.5 bg-gray-50 dark:bg-gray-750 border-r border-gray-100 dark:border-gray-700">
                    <button className="w-6 h-5 flex items-center justify-center rounded text-gray-300 hover:text-text-secondary hover:bg-gray-100 dark:hover:bg-gray-600 transition-colors disabled:opacity-20"
                      disabled={idx === 0}
                      onClick={() => favStore.reorder(idx, idx - 1)}
                    ><BreakerIcon name="arrow-up" size="xs" /></button>
                    <span className="text-[10px] text-text-tertiary">{idx + 1}</span>
                    <button className="w-6 h-5 flex items-center justify-center rounded text-gray-300 hover:text-text-secondary hover:bg-gray-100 dark:hover:bg-gray-600 transition-colors disabled:opacity-20"
                      disabled={idx === filteredFavorites.length - 1}
                      onClick={() => favStore.reorder(idx, idx + 1)}
                    ><BreakerIcon name="arrow-down" size="xs" /></button>
                  </div>

                  {/* 选题内容 */}
                  <div className="flex-1 p-3">
                    {/* 标题行 */}
                    <div className="flex items-start justify-between mb-1">
                      <div className="flex-1 min-w-0">
                        <h3 className="font-display text-sm text-text-primary truncate">{topic.keyword}</h3>
                        <div className="flex items-center gap-1.5 mt-0.5">
                          <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${scoreBadge(topic.score)}`}>{topic.score?.toFixed(0) || '--'}分</span>
                          <span className="text-[10px] text-text-tertiary inline-flex items-center gap-0.5"><BreakerIcon name={trendIcon(topic.trend)} size="xs" />{trendLabel(topic.trend)}</span>
                          {topic.category && <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-gray-100 dark:bg-gray-700 text-text-tertiary">{topic.category}</span>}
                        </div>
                      </div>
                      {/* 取消收藏 */}
                      <button className="w-6 h-6 flex items-center justify-center rounded-full text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors ml-1 shrink-0"
                        onClick={() => favStore.removeFavorite(topic.topic_id)}
                        title="取消收藏"
                      >
                        <svg className="w-3.5 h-3.5" fill="currentColor" stroke="none" viewBox="0 0 24 24">
                          <path d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12Z"/>
                        </svg>
                      </button>
                    </div>
                    {/* 指标 */}
                    {topic.metrics && (
                      <div className="grid grid-cols-4 gap-1 mt-2 text-center border-t border-gray-50 dark:border-gray-700 pt-2">
                        <div><span className="text-xs font-medium text-text-primary">{fmt(topic.metrics.likes)}</span><div className="text-[9px] text-text-tertiary">点赞</div></div>
                        <div><span className="text-xs font-medium text-text-primary">{fmt(topic.metrics.comments)}</span><div className="text-[9px] text-text-tertiary">评论</div></div>
                        <div><span className="text-xs font-medium text-text-primary">{fmt(topic.metrics.shares)}</span><div className="text-[9px] text-text-tertiary">转发</div></div>
                        <div><span className="text-xs font-medium text-text-primary">{fmt(topic.metrics.total)}</span><div className="text-[9px] text-text-tertiary">总量</div></div>
                      </div>
                    )}
                    {/* 操作 */}
                    <button className="mt-2 w-full py-1.5 rounded-lg text-xs font-medium bg-accent text-white hover:bg-accent-hover transition-colors active:scale-[0.98]"
                      onClick={() => startOne(topic)}
                    >开始制作</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* 确认清空弹窗 */}
        {showClearConfirm && (
          <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center" onClick={() => setShowClearConfirm(false)}>
            <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-xl p-6 w-80" onClick={e => e.stopPropagation()}>
              <h3 className="font-display text-lg text-text-primary mb-2">确认清空</h3>
              <p className="text-sm text-text-secondary mb-4">将删除收藏夹中所有 {favCount} 个选题，此操作不可撤销。</p>
              <div className="flex gap-2">
                <button className="flex-1 py-2.5 rounded-lg text-sm text-text-secondary bg-gray-100 dark:bg-gray-700 hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
                  onClick={() => setShowClearConfirm(false)}>取消</button>
                <button className="flex-1 py-2.5 rounded-lg text-sm text-white bg-error hover:bg-red-600 transition-colors"
                  onClick={doClear}>确认清空</button>
              </div>
            </div>
          </div>
        )}
      </div>
    </PageDecor>
  )
}
