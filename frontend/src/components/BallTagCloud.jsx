import { useMemo } from 'react'

// 球状标签云 — 多选兴趣标签，气泡排布
export default function BallTagCloud({
  tags = [],           // [{ value, label, count?, size? }]
  modelValue = [],     // selected values
  maxRows = 4,         // 最大行数，用于算高度
  maxCols = 4,         // 最大列数
  onUpdateModelValue,
  onSelect,
}) {
  // 把 tags 映射到网格 + 微随机偏移 → 球状排布
  const positionedTags = useMemo(() => {
    const n = tags.length
    if (n === 0) return []

    const cols = Math.min(maxCols, Math.ceil(Math.sqrt(n * 1.2)))
    const rows = Math.ceil(n / cols)

    return tags.map((tag, i) => {
      const row = Math.floor(i / cols)
      const col = i % cols

      // 列均分 X（留 24% 边距）
      const colSpan = 76 / cols
      const baseX = 12 + colSpan * col + colSpan / 2

      // 行均分 Y
      const rowSpan = 76 / rows
      const baseY = 12 + rowSpan * row + rowSpan / 2

      // 微随机偏移 — 球状不规则感
      const jitterX = Math.sin(i * 3.7 + 0.5) * 3 + Math.cos(i * 1.3) * 2
      const jitterY = Math.cos(i * 2.4 + 0.8) * 3 + Math.sin(i * 2.1) * 2

      return {
        ...tag,
        left: baseX + jitterX,
        top: baseY + jitterY,
      }
    })
  }, [tags, maxCols])

  // 动态高度
  const cloudHeight = useMemo(() => {
    if (tags.length === 0) return 120
    const cols = Math.min(maxCols, Math.ceil(Math.sqrt(tags.length * 1.2)))
    const rows = Math.ceil(tags.length / cols)
    return Math.max(200, rows * 82 + 40)
  }, [tags.length, maxCols])

  function isSelected(value) {
    return modelValue.includes(value)
  }

  function toggle(value) {
    const selected = [...modelValue]
    const idx = selected.indexOf(value)
    if (idx >= 0) {
      selected.splice(idx, 1)
    } else {
      selected.push(value)
    }
    onUpdateModelValue?.(selected)
    onSelect?.({ value, selected })
  }

  return (
    <div className="ball-tag-cloud relative" style={{ height: `${cloudHeight}px` }}>
      <div className="absolute inset-0">
        {tags.length === 0 && (
          /* 空状态 */
          <div className="absolute inset-0 flex items-center justify-center">
            <p className="text-sm text-text-tertiary">暂无标签</p>
          </div>
        )}

        {positionedTags.map((tag) => {
          const active = isSelected(tag.value)
          return (
            <div
              key={tag.value}
              className="absolute tag-bubble cursor-pointer select-none transition-all duration-300"
              style={{
                left: `${tag.left}%`,
                top: `${tag.top}%`,
                transform: `translate(-50%, -50%) scale(${active ? 1.15 : 1})`,
                zIndex: active ? 10 : 1,
              }}
              onClick={() => toggle(tag.value)}
            >
              <div
                className={`whitespace-nowrap px-3 py-1.5 rounded-full text-xs font-medium shadow-sm border-2 transition-colors duration-200 ${
                  active
                    ? 'bg-brand text-white border-brand shadow-brand/20'
                    : 'bg-white dark:bg-gray-700 text-text-secondary border-gray-200 dark:border-gray-600 hover:border-brand/50 hover:text-brand'
                }`}
              >
                {tag.label}
                {tag.count && <span className="ml-1 opacity-60 text-[10px]">{tag.count}</span>}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
