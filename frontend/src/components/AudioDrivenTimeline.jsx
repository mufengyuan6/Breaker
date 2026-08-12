import { useMemo } from 'react'

// AudioDrivenTimeline — 音频驱动时间轴展示（TTS标记+分镜对齐+节奏缓冲）
const CLIP_COLORS = [
  'bg-blue-500', 'bg-green-500', 'bg-purple-500', 'bg-amber-500', 'bg-cyan-500', 'bg-pink-500',
  'bg-indigo-500', 'bg-teal-500', 'bg-rose-500', 'bg-emerald-500',
]

const RHYTHM_CLASS = {
  fast: 'bg-orange-100 dark:bg-orange-900/20 text-orange-600',
  medium: 'bg-blue-100 dark:bg-blue-900/20 text-blue-600',
  slow: 'bg-purple-100 dark:bg-purple-900/20 text-purple-600',
}

const RHYTHM_LABEL = { fast: '快节奏', medium: '中等', slow: '慢节奏' }

const RHYTHM_VALUE = { fast: 0.5, medium: 1.0, slow: 2.0 }

export default function AudioDrivenTimeline({
  clips = [], // [{ duration, audioDur, buffer, text, type }]
  currentTime = -1,
  rhythm = 'medium', // fast / medium / slow
  totalDuration = 0,
  onSelectClip,
}) {
  const audioBase = useMemo(
    () => clips.reduce((s, c) => s + (c.audioDur || 0), 0).toFixed(1),
    [clips]
  )
  const totalBuffer = useMemo(
    () => clips.reduce((s, c) => s + (c.buffer || 0), 0).toFixed(1),
    [clips]
  )
  const playheadLeft = useMemo(() => {
    if (totalDuration <= 0) return 0
    return Math.min(100, (currentTime / totalDuration) * 100)
  }, [currentTime, totalDuration])

  const rhythmLabel = RHYTHM_LABEL[rhythm] || '中等'
  const rhythmClass = RHYTHM_CLASS[rhythm] || RHYTHM_CLASS.medium
  const rhythmBuffer = useMemo(() => {
    if (totalDuration <= 0 || clips.length === 0) return 0
    const totalBuf = clips.reduce((s, c) => s + (c.buffer || 0), 0)
    return +(totalBuf / clips.length).toFixed(1)
  }, [clips, totalDuration])

  function clipColor(i) {
    return CLIP_COLORS[i % CLIP_COLORS.length]
  }

  return (
    <div className="audio-timeline bg-white dark:bg-gray-800 rounded-xl border p-3">
      <div className="flex items-center gap-2 mb-3">
        <span className="text-sm">🎤</span>
        <h4 className="text-xs font-semibold text-text-primary">Audio-Driven 时间轴</h4>
        <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-blue-100 dark:bg-blue-900/20 text-blue-600">
          音频先行
        </span>
      </div>

      {/* Timeline track */}
      <div className="relative h-14 bg-gray-100 dark:bg-gray-700 rounded-xl overflow-hidden mb-2">
        {/* Audio track bar */}
        <div className="absolute inset-0 flex">
          {clips.map((clip, i) => (
            <div
              key={i}
              className={`h-full border-r border-white/20 transition-all cursor-pointer hover:brightness-110 ${clipColor(i)}`}
              style={{ width: `${clip.widthPercent}%` }}
              title={`片段#${i + 1}: ${clip.duration}s (${clip.type})`}
              onClick={() => onSelectClip?.(clip)}
            >
              {/* TTS marker */}
              <div className="h-1/2 flex items-center justify-center">
                <span className="text-[9px] text-white font-medium truncate px-1">
                  {clip.text ? `${clip.text.slice(0, 12)}...` : `S${i + 1}`}
                </span>
              </div>
              {/* Duration label */}
              <div className="h-1/2 flex items-center justify-center opacity-70">
                <span className="text-[8px] text-white font-mono">
                  {clip.audioDur}s + {clip.buffer}s
                </span>
              </div>
            </div>
          ))}
        </div>

        {/* Playhead */}
        {currentTime >= 0 && (
          <div
            className="absolute top-0 bottom-0 w-0.5 bg-red-500 z-10 transition-all"
            style={{ left: `${playheadLeft}%` }}
          >
            <div className="w-2 h-2 rounded-full bg-red-500 -ml-0.5 -mt-1" />
          </div>
        )}
      </div>

      {/* Legend / Metrics */}
      <div className="flex items-center justify-between text-[10px] text-text-tertiary">
        <span>
          {clips.length} 个分镜 · 总计 {totalDuration}s
        </span>
        <span>
          音频基准: {audioBase}s | 缓冲: {totalBuffer}s
        </span>
      </div>

      {/* Rhythm indicator */}
      <div className="mt-2 flex items-center gap-2">
        <span className="text-[10px] text-text-tertiary">节奏:</span>
        <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${rhythmClass}`}>{rhythmLabel}</span>
        <span className="text-[9px] text-text-tertiary ml-auto">缓冲 ≈ {rhythmBuffer}s/镜头</span>
      </div>
    </div>
  )
}
