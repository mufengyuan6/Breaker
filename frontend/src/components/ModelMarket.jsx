import { useState } from 'react'
import BreakerIcon from './BreakerIcon.jsx'

// 视频生成厂家（id 与后端 providers 配置一一对应）
const VIDEO_MODELS = [
  { id: 'kling', name: 'Kling 可灵', recommended: true },
  { id: 'doubao', name: 'Doubao 豆包' },
  { id: 'seedance', name: 'Seedance 即梦' },
  { id: 'sora', name: 'OpenAI Sora' },
  { id: 'veo', name: 'Google Veo' },
  { id: 'pika', name: 'Pika' },
  { id: 'wan', name: '阿里 Wan' },
]

export default function ModelMarket({ onVideoModelChange, onTtsModelChange }) {
  const [selectedVideo, setSelectedVideo] = useState('kling')

  function selectVideo(id) {
    setSelectedVideo(id)
    onVideoModelChange?.(id)
  }

  return (
    <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-100 dark:border-gray-700 p-3">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-medium text-text-primary flex items-center gap-1">
          <BreakerIcon name="sparkles" size="xs" /> 视频模型（厂家直连）
        </span>
        <span className="text-[10px] text-text-tertiary">直连官方 API</span>
      </div>

      {/* 厂家选择 */}
      <div className="space-y-1">
        {VIDEO_MODELS.map((m) => (
          <button
            key={m.id}
            className={`w-full flex items-center justify-between px-2 py-1.5 rounded text-xs transition-colors ${
              selectedVideo === m.id
                ? 'bg-brand/10 border border-brand/30 text-brand'
                : 'bg-gray-50 dark:bg-gray-700/50 text-text-secondary hover:bg-gray-100 dark:hover:bg-gray-700'
            }`}
            onClick={() => selectVideo(m.id)}
          >
            <div className="flex items-center gap-1.5">
              <span>{m.name}</span>
              {m.recommended && (
                <span className="text-[9px] px-1 rounded bg-green-100 dark:bg-green-900/30 text-green-600 dark:text-green-400">
                  推荐
                </span>
              )}
            </div>
            {selectedVideo === m.id && <BreakerIcon name="check" size="xs" className="text-brand" />}
          </button>
        ))}
      </div>

      <p className="mt-2 pt-2 border-t border-gray-100 dark:border-gray-700 text-[10px] text-text-tertiary leading-relaxed">
        厂家直连：在 <code className="px-1 rounded bg-gray-100 dark:bg-gray-700">configs/api_keys.yaml</code>
        的 <code className="px-1 rounded bg-gray-100 dark:bg-gray-700">video_generation.providers</code>
        启用对应厂家并填 API Key 后，「确认视频」即调用该厂家真实生成。
      </p>
    </div>
  )
}
