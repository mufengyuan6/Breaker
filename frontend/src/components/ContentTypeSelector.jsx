const TYPES = [
  { value: 'video', icon: '🎬', label: '视频', desc: '分镜+配音+合成' },
  { value: 'image_text', icon: '🖼', label: '图文', desc: '图片+配文+编辑' },
  { value: 'text', icon: '📝', label: '文案', desc: '写作+润色+排版' },
]

// ContentTypeSelector — 三类内容入口选择（视频/图文/文案）
export default function ContentTypeSelector({ activeType = 'video', onSelect }) {
  return (
    <div className="content-type-selector flex gap-2">
      {TYPES.map((t) => (
        <button
          key={t.value}
          className={`flex-1 py-3 rounded-xl text-center transition-all active:scale-[0.97] ${
            activeType === t.value
              ? 'bg-brand text-white shadow-md shadow-brand/20'
              : 'bg-white dark:bg-gray-800 text-text-secondary border border-gray-200 dark:border-gray-600 hover:border-brand/30'
          }`}
          onClick={() => onSelect(t.value)}
        >
          <div className="text-xl mb-0.5">{t.icon}</div>
          <div className="text-xs font-semibold">{t.label}</div>
          <div className="text-[10px] opacity-60 mt-0.5">{t.desc}</div>
        </button>
      ))}
    </div>
  )
}
