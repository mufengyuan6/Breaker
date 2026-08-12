import SkeletonLoader from './SkeletonLoader.jsx'

function statusLabel(s) {
  const m = { published: '已发布', draft: '草稿', scheduled: '已排期', failed: '失败', queued: '排队中', generating: '生成中' }
  return m[s] || s
}
function statusBadge(s) {
  const m = {
    published: 'bg-green-100 dark:bg-green-900/20 text-green-600',
    draft: 'bg-gray-100 dark:bg-gray-700 text-text-secondary',
    scheduled: 'bg-amber-100 dark:bg-amber-900/20 text-amber-600',
    failed: 'bg-red-100 dark:bg-red-900/20 text-red-600',
    queued: 'bg-blue-100 dark:bg-blue-900/20 text-blue-600',
    generating: 'bg-purple-100 dark:bg-purple-900/20 text-purple-600',
  }
  return m[s] || 'bg-gray-100 text-text-secondary'
}
function formatNum(n) {
  if (!n) return '0'
  return n > 9999 ? `${(n / 10000).toFixed(1)}万` : Number(n).toLocaleString()
}

// WorksList — 作品列表+生产状态
export default function WorksList({
  works = [],
  loading = false,
  activeFilter = 'all',
  filters = [],
  emptyMessage = '暂无作品',
  onFilter,
  onSelect,
  onSchedule,
}) {
  return (
    <div className="works-list space-y-3">
      {/* 状态筛选 */}
      <div className="flex gap-2 overflow-x-auto pb-1">
        {filters.map((f) => (
          <button
            key={f.value}
            className={`px-3 py-1.5 rounded-full text-xs font-medium whitespace-nowrap transition-colors ${
              activeFilter === f.value
                ? 'bg-brand text-white'
                : 'bg-gray-100 dark:bg-gray-800 text-text-secondary hover:text-text-primary'
            }`}
            onClick={() => onFilter(f.value)}
          >
            {f.label}
            {f.count !== null && <span className="ml-1 opacity-70">{f.count}</span>}
          </button>
        ))}
      </div>

      {/* Loading */}
      {loading && <SkeletonLoader count={3} />}

      {/* Empty */}
      {!loading && works.length === 0 && (
        <div className="text-center py-12">
          <div className="text-3xl mb-2 opacity-30">📭</div>
          <p className="text-sm text-text-secondary">{emptyMessage}</p>
        </div>
      )}

      {/* Works cards */}
      {works.map((work) => (
        <div
          key={work.id}
          className="bg-surface rounded-2xl shadow-sm p-4 cursor-pointer hover:shadow-md transition-shadow active:scale-[0.98]"
          onClick={() => onSelect(work)}
        >
          <div className="flex items-start gap-3">
            {/* Thumbnail */}
            <div className="w-16 h-16 rounded-xl bg-gray-200 dark:bg-gray-700 flex-shrink-0 overflow-hidden">
              {work.thumbnail_url ? (
                <img src={work.thumbnail_url} className="w-full h-full object-cover" alt="" />
              ) : (
                <span className="flex items-center justify-center w-full h-full text-2xl opacity-30">🎬</span>
              )}
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-sm font-semibold text-text-primary line-clamp-2">{work.title}</h3>
              <p className="text-xs text-text-tertiary mt-0.5">{work.topic_keyword}</p>
              <div className="flex items-center gap-2 mt-1.5">
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${statusBadge(work.status)}`}>
                  {statusLabel(work.status)}
                </span>
                {work.platform && <span className="text-[10px] text-text-tertiary">@{work.platform}</span>}
              </div>
            </div>
          </div>

          {/* 生成中提示 */}
          {(work.status === 'queued' || work.status === 'generating') && (
            <div className="mt-3 pt-2 border-t border-gray-100 dark:border-gray-800">
              <div className="flex items-center gap-2 text-[10px] text-text-tertiary">
                <span className="w-4 h-4 rounded-full border-2 border-brand border-t-transparent animate-spin inline-block"></span>
                <span>{work.status === 'queued' ? '排队中...' : `生成中... 预计${work.eta || '?'}分钟`}</span>
              </div>
            </div>
          )}

          {/* Metrics (published) */}
          {work.status === 'published' && work.metrics && (
            <div className="flex gap-3 mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
              <div className="text-center flex-1">
                <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.plays)}</div>
                <div className="text-[10px] text-text-tertiary">播放</div>
              </div>
              <div className="text-center flex-1">
                <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.likes)}</div>
                <div className="text-[10px] text-text-tertiary">点赞</div>
              </div>
              <div className="text-center flex-1">
                <div className="text-sm font-bold text-text-primary">{formatNum(work.metrics.sharing)}</div>
                <div className="text-[10px] text-text-tertiary">分享</div>
              </div>
            </div>
          )}

          {/* 排期按钮 (draft / generating) */}
          {(work.status === 'draft' || work.status === 'generating') && (
            <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
              <button
                className="w-full py-2 rounded-xl bg-brand/10 text-brand text-xs font-medium hover:bg-brand/20 transition-colors"
                onClick={(e) => {
                  e.stopPropagation()
                  onSchedule(work)
                }}
              >
                📅 排期发布
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
