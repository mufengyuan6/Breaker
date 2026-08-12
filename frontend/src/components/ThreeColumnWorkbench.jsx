// ThreeColumnWorkbench — 三列工作台布局（选题列表 1fr + 预览 2fr + AI对话 2fr）
export default function ThreeColumnWorkbench({
  contentType = 'video',            // video | image_text | text
  powerMode = 'draft_pending',      // draft_pending | draft_confirmed | production_mode
  showAudioTimeline = true,
  showModelMarket = true,
  left = null,
  center = null,
  audioTimeline = null,
  modelMarket = null,
  right = null,
}) {
  // AI centered during draft_pending → fixed center, wider
  const rightColClass = powerMode === 'draft_pending' ? 'w-2/5' : 'w-1/3'

  return (
    <div className="three-column-workbench h-full flex gap-3">
      {/* Left column: 选题列表 (1fr) */}
      <div className="flex-shrink-0 w-1/5 min-w-[180px] overflow-y-auto border-r border-gray-100 dark:border-gray-800 pr-3">
        {left}
      </div>

      {/* Center column: 预览 + 时间轴 (2fr) */}
      <div className="flex-1 min-w-0 flex flex-col gap-2">
        {center}

        {/* Audio-Driven 时间轴（视频类） */}
        {contentType === 'video' && showAudioTimeline && <div className="mt-2">{audioTimeline}</div>}

        {/* 模型选择（视频类） */}
        {contentType === 'video' && showModelMarket && <div className="mt-2">{modelMarket}</div>}
      </div>

      {/* Right column: AI 对话 / Director 编辑 (2fr)，权力交接控制位置 */}
      <div className={`flex-shrink-0 transition-all duration-500 overflow-hidden ${rightColClass}`}>
        {right}
      </div>
    </div>
  )
}
