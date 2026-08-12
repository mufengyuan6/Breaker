import { useState } from 'react'

const CATEGORIES = [
  { value: 'all', label: '全部' },
  { value: 'topic', label: '选题' },
  { value: 'template_params', label: '模板参数' },
  { value: 'reference_video', label: '外部参考' },
  { value: 'copywriting_style', label: '文案风格' },
  { value: 'image_style', label: '图片风格' },
]

function typeIcon(type) {
  const m = {
    topic: '🔍', template_params: '🎨', reference_video: '📹',
    reference_image: '🖼', copywriting_style: '📝', image_style: '🌈',
  }
  return m[type] || '📌'
}

// CollectionBrowser — 收藏偏好库浏览（Screen5），结构化分类+搜索
export default function CollectionBrowser({ items = [], onApply, onImport }) {
  const [activeCategory, setActiveCategory] = useState('all')

  const filteredItems = activeCategory === 'all'
    ? items
    : items.filter((i) => i.category === activeCategory || i.type === activeCategory)

  return (
    <div className="collection-browser bg-surface rounded-2xl shadow-sm p-5">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold text-text-primary">收藏偏好库</h3>
        <span className="text-[10px] text-text-tertiary">{items.length} 项</span>
      </div>

      {/* Category filter */}
      <div className="flex gap-1 overflow-x-auto pb-1 mb-3">
        {CATEGORIES.map((c) => (
          <button
            key={c.value}
            className={`text-[10px] px-2 py-1 rounded-full whitespace-nowrap transition-colors ${
              activeCategory === c.value
                ? 'bg-brand text-white'
                : 'bg-gray-100 dark:bg-gray-700 text-text-secondary hover:text-brand'
            }`}
            onClick={() => setActiveCategory(c.value)}
          >
            {c.label}
          </button>
        ))}
      </div>

      {/* Items */}
      {filteredItems.length === 0 ? (
        <div className="text-center py-6">
          <p className="text-xs text-text-tertiary">暂无收藏</p>
        </div>
      ) : (
        <div className="space-y-2 max-h-60 overflow-y-auto">
          {filteredItems.map((item) => (
            <div
              key={item.id}
              className="flex items-start gap-3 py-2 border-b border-gray-50 dark:border-gray-800 last:border-0"
            >
              {/* Type icon */}
              <span className="text-sm mt-0.5">{typeIcon(item.type)}</span>
              <div className="flex-1 min-w-0">
                <p className="text-xs text-text-primary line-clamp-1 font-medium">{item.title || item.keyword || '未命名'}</p>
                <div className="flex items-center gap-1.5 mt-0.5">
                  <span className="text-[10px] text-text-tertiary">{item.category || '未分类'}</span>
                  {item.tags?.length > 0 && (
                    <span className="text-[10px] text-brand/60">{item.tags.slice(0, 2).join(' · ')}</span>
                  )}
                </div>
                {/* 模板参数展示 */}
                {item.params && (
                  <div className="flex gap-1 mt-1 flex-wrap">
                    {Object.entries(item.params).map(([k, v]) => (
                      <span key={k} className="text-[9px] px-1 py-0.5 rounded bg-gray-100 dark:bg-gray-700 text-text-tertiary">
                        {k}:{v}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              {/* Apply button */}
              {(item.type === 'template_params' || item.type === 'reference_video') && (
                <button
                  className="text-[10px] px-2 py-1 rounded-lg bg-brand/10 text-brand hover:bg-brand/20 transition-colors flex-shrink-0"
                  onClick={() => onApply(item)}
                >
                  应用
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Add button */}
      <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
        <button
          className="w-full py-2 rounded-xl border border-dashed border-gray-300 dark:border-gray-600 text-xs text-text-secondary hover:text-brand hover:border-brand transition-colors"
          onClick={onImport}
        >
          + 导入收藏
        </button>
      </div>
    </div>
  )
}
