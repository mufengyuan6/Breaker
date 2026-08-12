export default function PhaseHint({ stage = null, msg = '' }) {
  const stageText = !stage ? '分析中...' : `阶段 ${stage}`

  const stageColor = !stage
    ? 'bg-gray-200 dark:bg-gray-700 text-text-tertiary'
    : stage === 1
      ? 'bg-green-100 dark:bg-green-900/30 text-green-600'
      : stage === 2
        ? 'bg-blue-100 dark:bg-blue-900/30 text-blue-600'
        : 'bg-purple-100 dark:bg-purple-900/30 text-purple-600'

  const stageDot = !stage
    ? 'bg-gray-400'
    : stage === 1
      ? 'bg-green-500'
      : stage === 2
        ? 'bg-blue-500'
        : 'bg-purple-500'

  return (
    <div className="phase-hint bg-gray-50 dark:bg-gray-800 rounded-lg px-4 py-3 mb-2 border border-gray-100 dark:border-gray-700 text-center transition-all duration-300">
      <div className="flex items-center justify-center gap-2 text-sm text-text-secondary">
        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${stageColor}`}>
          <span className={`w-1.5 h-1.5 rounded-full ${stageDot}`}></span>
          {stageText}
        </span>
      </div>
      <p className="text-xs text-text-tertiary mt-1">{msg}</p>
    </div>
  )
}
