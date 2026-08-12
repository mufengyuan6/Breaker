import { useFavoritesStore } from '@/stores/favorites'
import BreakerIcon from './BreakerIcon.jsx'

const FORMAT_LABELS = { video: '视频', image: '图文', text: '纯文字' }

function formatNum(n) {
  if (n == null) return '--'
  if (n >= 10000) return (n / 10000).toFixed(1) + 'w'
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k'
  return String(n)
}

export default function TopicCard({ topic, selected = false, showProduceBtn = false, onSelect, onProduce }) {
  const favStore = useFavoritesStore()
  const favd = favStore.isFavorited(topic.topic_id)

  function onToggleFav() {
    favStore.toggleFavorite(topic)
    // 不发射事件，store 已处理
  }

  const formatLabel = FORMAT_LABELS[topic.format] || topic.format

  const s = topic.score || 0
  const scoreClass = s >= 85
    ? 'bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400'
    : s >= 70
      ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400'
      : 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400'

  const t = topic.trend || 'stable'
  const trendClass = t === 'rising' ? 'text-green-500' : t === 'falling' ? 'text-red-400' : 'text-gray-400'
  const trendIcon = t === 'rising' ? 'arrow-up' : t === 'falling' ? 'arrow-down' : 'minus'
  const trendLabel = { rising: '上升', falling: '下降', stable: '稳定' }[t] || t

  const hasMetrics = !!topic.metrics

  return (
    <div
      className={`topic-card rounded-2xl p-5 transition-all duration-200 hover:shadow-md active:scale-[0.98] border relative ${
        selected
          ? 'bg-brand/5 border-brand shadow-sm'
          : 'bg-white dark:bg-gray-800 border-gray-100 dark:border-gray-700 shadow-sm'
      }`}
      onClick={() => onSelect(topic)}
    >
      {/* 收藏按钮（右上角） */}
      <button
        className={`absolute top-3 right-3 w-8 h-8 flex items-center justify-center rounded-full transition-all duration-200 z-10 ${
          favd ? 'text-red-500 bg-red-50 dark:bg-red-900/20' : 'text-gray-300 hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/10'
        }`}
        onClick={(e) => {
          e.stopPropagation()
          onToggleFav()
        }}
        title={favd ? '取消收藏' : '收藏'}
      >
        <svg className="w-4 h-4" fill={favd ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round"
            d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12Z" />
        </svg>
      </button>

      {/* 顶部：评分 + 趋势 */}
      <div className="flex items-center justify-between mb-3 pr-6">
        <div className="flex items-center gap-2">
          {/* 评分徽章 */}
          <span className={`text-xs font-bold px-2 py-0.5 rounded-md ${scoreClass}`}>
            {topic.score?.toFixed(0) || '--'}分
          </span>
          {/* 形式标签 */}
          {topic.format && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 dark:bg-gray-700 text-text-secondary">
              {formatLabel}
            </span>
          )}
        </div>
        {/* 趋势箭头 */}
        <div className={`flex items-center gap-1 text-xs ${trendClass}`}>
          <BreakerIcon name={trendIcon} size="xs" />
          <span>{trendLabel}</span>
        </div>
      </div>

      {/* 标题 */}
      <h3 className="font-display text-base text-text-primary mb-1 leading-snug pr-6">
        {topic.keyword || topic.title || '未命名选题'}
      </h3>
      {topic.description && (
        <p className="text-xs text-text-tertiary mb-3 line-clamp-2">{topic.description}</p>
      )}

      {/* 数据指标 */}
      {hasMetrics && (
        <div className="grid grid-cols-4 gap-2 mb-3 py-2 border-t border-b border-gray-100 dark:border-gray-700">
          <div className="text-center">
            <div className="text-sm font-semibold text-text-primary">{formatNum(topic.metrics?.likes)}</div>
            <div className="text-[10px] text-text-tertiary">点赞</div>
          </div>
          <div className="text-center">
            <div className="text-sm font-semibold text-text-primary">{formatNum(topic.metrics?.comments)}</div>
            <div className="text-[10px] text-text-tertiary">评论</div>
          </div>
          <div className="text-center">
            <div className="text-sm font-semibold text-text-primary">{formatNum(topic.metrics?.shares)}</div>
            <div className="text-[10px] text-text-tertiary">转发</div>
          </div>
          <div className="text-center">
            <div className="text-sm font-semibold text-text-primary">{formatNum(topic.metrics?.total)}</div>
            <div className="text-[10px] text-text-tertiary">总量</div>
          </div>
        </div>
      )}

      {/* 底部标签 + 操作 */}
      <div className="flex items-center gap-2 flex-wrap">
        {(topic.tags || []).slice(0, 3).map((tag) => (
          <span key={tag} className="text-[10px] px-2 py-0.5 rounded-full bg-gray-50 dark:bg-gray-700 text-text-tertiary">
            {tag}
          </span>
        ))}
        {topic.source && <span className="text-[10px] text-text-tertiary ml-auto">来源：{topic.source}</span>}
      </div>

      {/* 开始制作按钮 */}
      {showProduceBtn && (
        <button
          className="mt-3 w-full py-2 rounded-lg text-sm font-medium bg-accent text-white hover:bg-accent-hover transition-colors active:scale-[0.98]"
          onClick={(e) => {
            e.stopPropagation()
            onProduce(topic)
          }}
        >
          开始制作
        </button>
      )}
    </div>
  )
}
