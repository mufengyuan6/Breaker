import { useState } from 'react'

// ImportConfirm — 外部导入交互确认（Screen5）：粘贴链接 → 特征检测确认 → 完成
const DEFAULT_FEATURES = [
  { key: 'warm_tone', label: '色调', icon: '🎨', detail: '暖橙调' },
  { key: 'center_comp', label: '构图', icon: '📐', detail: '中心对称' },
  { key: 'big_title', label: '标题排版', icon: '🔤', detail: '大字+数字' },
  { key: 'overall_vibe', label: '整体氛围', icon: '✨', detail: '温馨感' },
]

const CATEGORY_MAP = {
  warm_tone: '暖色调参考',
  center_comp: '构图参考',
  big_title: '标题排版',
  overall_vibe: '氛围感',
}

export default function ImportConfirm({ onConfirm, onCancel }) {
  const [step, setStep] = useState('input') // input | confirm | done
  const [importUrl, setImportUrl] = useState('')
  const [selected, setSelected] = useState([])
  const [customDim, setCustomDim] = useState('')
  const [detectedFeatures, setDetectedFeatures] = useState(DEFAULT_FEATURES)

  const autoCategories = selected.map((k) => CATEGORY_MAP[k]).filter(Boolean).join('、')

  function toggleFeature(key) {
    setSelected((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]))
  }

  function analyze() {
    if (!importUrl.trim()) return
    setStep('confirm')
  }

  function confirm() {
    onConfirm?.({
      url: importUrl,
      selected,
      customDim: customDim.trim(),
      detectedFeatures,
    })
    setStep('done')
  }

  function reset() {
    setStep('input')
    setImportUrl('')
    setSelected([])
    setCustomDim('')
    onCancel?.()
  }

  return (
    <div className="import-confirm bg-surface rounded-2xl shadow-sm p-5">
      <h3 className="text-sm font-semibold text-text-primary mb-3">导入参考素材</h3>

      {/* Step 1: Input */}
      {step === 'input' && (
        <div className="space-y-3">
          <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-4 border-2 border-dashed border-gray-300 dark:border-gray-600 text-center">
            <p className="text-2xl mb-1">📤</p>
            <p className="text-xs text-text-secondary">粘贴链接 或 拖拽图片</p>
            <input
              value={importUrl}
              onChange={(e) => setImportUrl(e.target.value)}
              onKeyUp={(e) => e.key === 'Enter' && analyze()}
              className="mt-2 w-full px-3 py-2 rounded-xl bg-white dark:bg-gray-600 border border-gray-200 dark:border-gray-500 text-xs text-text-primary outline-none focus:border-brand/30"
              placeholder="https://..."
            />
          </div>
          <button
            className="w-full py-2.5 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 disabled:opacity-40 transition-colors"
            disabled={!importUrl.trim()}
            onClick={analyze}
          >
            分析素材
          </button>
        </div>
      )}

      {/* Step 2: Feature detection + confirmation */}
      {step === 'confirm' && (
        <div className="space-y-3">
          <div className="bg-gray-50 dark:bg-gray-700 rounded-xl p-3">
            <p className="text-[10px] text-text-tertiary mb-1">系统检测到以下特征</p>
            <div className="grid grid-cols-2 gap-1.5">
              {detectedFeatures.map((f) => {
                const isSelected = selected.includes(f.key)
                return (
                  <div
                    key={f.key}
                    className={`flex items-center gap-2 bg-white dark:bg-gray-600 rounded-lg px-2.5 py-1.5 cursor-pointer hover:ring-1 hover:ring-brand/30 transition-all ${
                      isSelected ? 'ring-2 ring-brand/40 bg-brand/5' : ''
                    }`}
                    onClick={() => toggleFeature(f.key)}
                  >
                    <span className="text-xs">{f.icon}</span>
                    <span className="text-[10px] text-text-primary flex-1">{f.label}</span>
                    <span className="text-[10px] text-text-tertiary">{f.detail}</span>
                    <span
                      className={`w-4 h-4 rounded border flex-shrink-0 flex items-center justify-center text-[10px] ${
                        isSelected ? 'bg-brand border-brand text-white' : 'border-gray-300 dark:border-gray-600'
                      }`}
                    >
                      {isSelected ? '✓' : ''}
                    </span>
                  </div>
                )
              })}
            </div>
          </div>

          <div className="text-center">
            <p className="text-xs text-text-secondary">你喜欢这个的什么？</p>
            <p className="text-[10px] text-text-tertiary mt-0.5">选中的特征将自动归入对应分类</p>
          </div>

          {/* Custom dimension */}
          <div className="flex gap-2">
            <input
              value={customDim}
              onChange={(e) => setCustomDim(e.target.value)}
              className="flex-1 px-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-700 text-xs border border-gray-200 dark:border-gray-600 outline-none focus:border-brand/30"
              placeholder="其他补充特征..."
            />
          </div>

          <div className="flex gap-2">
            <button
              className="flex-1 py-2.5 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 disabled:opacity-40 transition-colors"
              disabled={selected.length === 0}
              onClick={confirm}
            >
              ✓ 确认导入
            </button>
            <button
              className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs hover:text-red-500 transition-colors"
              onClick={reset}
            >
              取消
            </button>
          </div>
        </div>
      )}

      {/* Done */}
      {step === 'done' && (
        <div className="text-center py-4">
          <p className="text-2xl mb-1">✅</p>
          <p className="text-xs text-text-secondary">已导入 {selected.length} 个特征</p>
          <p className="text-[10px] text-text-tertiary mt-1">归入 {autoCategories} 等分类</p>
        </div>
      )}
    </div>
  )
}
