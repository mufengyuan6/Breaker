import { useState } from 'react'

// AIColorPanel — 色彩调整面板：ComparisonView + ExplanationBlock + FineTuneSliders + PresetSelector
const SCENE_PRESETS = [
  { value: 'indoor', label: '室内' }, { value: 'outdoor', label: '室外' },
  { value: 'night', label: '夜晚' }, { value: 'sunset', label: '黄昏' },
  { value: 'closeup', label: '特写' }, { value: 'wide', label: '远景' },
  { value: 'chinese', label: '国风' }, { value: 'modern', label: '现代' },
  { value: 'tech', label: '科技' }, { value: 'nature', label: '自然' },
]

const SCENE_LABELS = {
  indoor: '室内暖光', outdoor: '室外自然光', night: '夜晚暗调', sunset: '黄昏暖金',
  closeup: '特写柔和', wide: '远景通透', chinese: '国风古韵', modern: '现代简洁',
  tech: '科技冷蓝', nature: '自然绿意',
}

const SLIDERS = [
  { key: 'hue', label: '色相', min: -180, max: 180, step: 1 },
  { key: 'saturation', label: '饱和', min: 0, max: 200, step: 1 },
  { key: 'brightness', label: '亮度', min: 0, max: 200, step: 1 },
  { key: 'contrast', label: '对比', min: 0, max: 200, step: 1 },
]

const PALETTES = [
  { name: '暖日', colors: ['#FFF3E0', '#FFCC80', '#FF9800', '#E65100'] },
  { name: '冷月', colors: ['#E3F2FD', '#90CAF9', '#1976D2', '#0D47A1'] },
  { name: '青翠', colors: ['#E8F5E9', '#A5D6A7', '#43A047', '#1B5E20'] },
  { name: '烟紫', colors: ['#F3E5F5', '#CE93D8', '#7B1FA2', '#4A148C'] },
  { name: '专业灰', colors: ['#FAFAFA', '#BDBDBD', '#757575', '#212121'] },
  { name: '国风墨', colors: ['#F5F5F0', '#D4C4A8', '#8B4513', '#2C1810'] },
]

const DEFAULTS = {
  indoor: { hue: 0, saturation: 105, brightness: 110, contrast: 100 },
  outdoor: { hue: 0, saturation: 120, brightness: 105, contrast: 105 },
  night: { hue: -10, saturation: 80, brightness: 70, contrast: 120 },
  sunset: { hue: 20, saturation: 130, brightness: 95, contrast: 110 },
  closeup: { hue: 0, saturation: 90, brightness: 105, contrast: 95 },
  wide: { hue: 0, saturation: 110, brightness: 100, contrast: 110 },
  chinese: { hue: 5, saturation: 70, brightness: 90, contrast: 115 },
  modern: { hue: 0, saturation: 85, brightness: 105, contrast: 105 },
  tech: { hue: -5, saturation: 80, brightness: 100, contrast: 120 },
  nature: { hue: 10, saturation: 115, brightness: 100, contrast: 100 },
}

function hexToHSL(hex) {
  const r = parseInt(hex.slice(1, 3), 16) / 255
  const g = parseInt(hex.slice(3, 5), 16) / 255
  const b = parseInt(hex.slice(5, 7), 16) / 255
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  if (max === min) return { h: 0, s: 0, l: l * 100 }
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  let h
  switch (max) {
    case r: h = ((g - b) / d + (g < b ? 6 : 0)) / 6; break
    case g: h = ((b - r) / d + 2) / 6; break
    default: h = ((r - g) / d + 4) / 6; break
  }
  return { h: h * 360, s: s * 100, l: l * 100 }
}

export default function AIColorPanel({ scene = '', originalSrc = '', themeContext = '美食赛道 → 暖色调主导', onApplyColor, onClose }) {
  const [activeScene, setActiveScene] = useState(scene || 'indoor')
  const [values, setValues] = useState({ hue: 0, saturation: 100, brightness: 100, contrast: 100 })

  const sceneLabel = SCENE_LABELS[activeScene] || ''

  const explanation = {
    theme: themeContext || `${activeScene}赛道`,
    hue: `H=${values.hue > 0 ? '+' : ''}${values.hue}`,
    saturation: `S=${values.saturation}%`,
    brightness: `V=${values.brightness}%`,
    scene: sceneLabel,
  }

  // After filter style
  const afterFilter = {
    filter: `hue-rotate(${values.hue}deg) saturate(${values.saturation / 100}) brightness(${values.brightness / 100}) contrast(${values.contrast / 100})`,
  }

  function selectScene(val) {
    setActiveScene(val)
    setValues({ ...(DEFAULTS[val] || DEFAULTS.indoor) })
  }

  function updateValue(key, val) {
    setValues((prev) => ({ ...prev, [key]: val }))
  }

  function applyPalette(palette) {
    const midColor = palette.colors[2]
    const hsl = hexToHSL(midColor)
    if (hsl) {
      setValues((prev) => ({ ...prev, hue: hsl.h - 180, saturation: hsl.s * 2 }))
    }
  }

  function applyColors() {
    onApplyColor?.({
      scene: activeScene,
      ...values,
      explanation,
    })
  }

  return (
    <div className="ai-color-panel bg-gray-50 dark:bg-gray-800/50 rounded-xl overflow-hidden">
      <div className="px-4 py-3 border-b border-gray-100 dark:border-gray-700">
        <div className="flex items-center justify-between mb-2">
          <h4 className="text-xs font-semibold text-text-primary">
            场景级调色盘
            {activeScene && <span className="text-text-tertiary ml-1 font-normal">({sceneLabel})</span>}
          </h4>
          <span className="text-[10px] text-text-tertiary">{explanation.theme}</span>
        </div>
        <p className="text-[10px] text-text-tertiary">基于你的赛道定位 + 场景匹配的个性化色调</p>
      </div>

      {/* ComparisonView: 双图对比 */}
      <div className="px-4 py-3">
        <div className="text-[10px] text-text-tertiary font-medium mb-1.5">调色对比</div>
        <div className="grid grid-cols-2 gap-2">
          {/* Before */}
          <div className="rounded-xl overflow-hidden border border-gray-200 dark:border-gray-600 bg-surface">
            <div className="aspect-video flex items-center justify-center text-xs text-text-tertiary">
              {!originalSrc ? <span className="opacity-50">原图</span> : <img src={originalSrc} className="w-full h-full object-cover" alt="原图" />}
            </div>
            <div className="text-center py-1 text-[10px] text-text-tertiary bg-gray-100 dark:bg-gray-700">调色前</div>
          </div>
          {/* After */}
          <div className="rounded-xl overflow-hidden border-2 border-brand/30 bg-white dark:bg-gray-700">
            <div className="aspect-video flex items-center justify-center text-xs text-text-tertiary">
              {!originalSrc ? (
                <span className="opacity-50">预览</span>
              ) : (
                <img src={originalSrc} className="w-full h-full object-cover" style={afterFilter} alt="调色后" />
              )}
            </div>
            <div className="text-center py-1 text-[10px] text-brand font-medium bg-brand/5">调色后</div>
          </div>
        </div>
      </div>

      {/* ExplanationBlock: 可解释文本 */}
      <div className="px-4 py-3 border-t border-gray-100 dark:border-gray-700/50">
        <div className="text-[10px] text-text-tertiary font-medium mb-1.5">调色依据（可解释）</div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[10px]">
          <div className="flex items-center justify-between bg-white dark:bg-gray-700 rounded-lg px-2.5 py-1.5">
            <span className="text-text-tertiary">定位</span>
            <span className="text-text-primary font-medium">{explanation.theme}</span>
          </div>
          <div className="flex items-center justify-between bg-white dark:bg-gray-700 rounded-lg px-2.5 py-1.5">
            <span className="text-text-tertiary">色相</span>
            <span className="text-text-primary font-mono">{explanation.hue}</span>
          </div>
          <div className="flex items-center justify-between bg-white dark:bg-gray-700 rounded-lg px-2.5 py-1.5">
            <span className="text-text-tertiary">饱和度</span>
            <span className="text-text-primary font-mono">{explanation.saturation}</span>
          </div>
          <div className="flex items-center justify-between bg-white dark:bg-gray-700 rounded-lg px-2.5 py-1.5">
            <span className="text-text-tertiary">明度</span>
            <span className="text-text-primary font-mono">{explanation.brightness}</span>
          </div>
          <div className="flex items-center justify-between bg-white dark:bg-gray-700 rounded-lg px-2.5 py-1.5 col-span-2">
            <span className="text-text-tertiary">场景</span>
            <span className="text-text-primary font-medium">{explanation.scene}</span>
          </div>
        </div>
      </div>

      {/* FineTuneSliders + PresetSelector */}
      <div className="px-4 py-3 border-t border-gray-100 dark:border-gray-700/50">
        {/* 场景快速选择 */}
        <div className="flex gap-1 flex-wrap mb-3">
          {SCENE_PRESETS.map((s) => (
            <button
              key={s.value}
              className={`text-[10px] px-2 py-1 rounded-full transition-colors ${
                activeScene === s.value
                  ? 'bg-brand text-white'
                  : 'bg-white dark:bg-gray-700 text-text-secondary border border-gray-200 dark:border-gray-600 hover:border-brand/40'
              }`}
              onClick={() => selectScene(s.value)}
            >
              {s.label}
            </button>
          ))}
        </div>

        {/* 滑块 */}
        <div className="space-y-2.5">
          {SLIDERS.map((slider) => (
            <div key={slider.key} className="flex items-center gap-2">
              <span className="text-[10px] text-text-tertiary w-8 flex-shrink-0">{slider.label}</span>
              <input
                type="range"
                min={slider.min}
                max={slider.max}
                step={slider.step}
                value={values[slider.key]}
                className="flex-1 h-1 accent-brand"
                onChange={(e) => updateValue(slider.key, Number(e.target.value))}
              />
              <span className="text-[10px] text-text-primary w-8 text-right font-mono">{values[slider.key]}</span>
            </div>
          ))}
        </div>

        {/* 预设色板 */}
        <div className="flex gap-1.5 mb-3">
          {PALETTES.map((palette) => (
            <button key={palette.name} className="flex-1 group relative" onClick={() => applyPalette(palette)}>
              <div className="h-8 rounded-lg overflow-hidden flex" title={palette.name}>
                {palette.colors.map((color, ci) => (
                  <div key={ci} className="flex-1" style={{ backgroundColor: color }} />
                ))}
              </div>
              <span className="text-[9px] text-text-tertiary mt-0.5 block text-center group-hover:text-brand transition-colors">
                {palette.name}
              </span>
            </button>
          ))}
        </div>

        {/* 应用按钮 */}
        <button
          className="w-full py-2.5 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 transition-colors"
          onClick={applyColors}
        >
          应用调色 →
        </button>
      </div>
    </div>
  )
}
