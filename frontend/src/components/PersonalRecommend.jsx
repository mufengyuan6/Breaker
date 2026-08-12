import { useState } from 'react'
import BallTagCloud from './BallTagCloud.jsx'

const STAGE_LABELS = { 1: '阶段1·有经验', 2: '阶段2·想进AI', 3: '阶段3·新手引导' }

// PersonalRecommend — 个人专属推荐区，Screen1 顶部
export default function PersonalRecommend({ personalTopics = [], userStage = 0, onConfirm }) {
  const [selectedTopics, setSelectedTopics] = useState([])

  const stageLabel = STAGE_LABELS[userStage] || ''

  return (
    <div className="personal-recommend rounded-2xl bg-accent/5 dark:bg-accent/10 p-4 mb-3">
      {/* Header */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className="text-sm">🎯</span>
          <h2 className="text-sm font-bold text-text-primary">个人专属推荐</h2>
          {userStage && (
            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-brand/10 text-brand font-medium">
              {stageLabel}
            </span>
          )}
        </div>
        <span className="text-[10px] text-text-tertiary">基于你的画像</span>
      </div>

      {/* 推荐标签云 */}
      {personalTopics.length > 0 ? (
        <BallTagCloud
          modelValue={selectedTopics}
          onUpdateModelValue={setSelectedTopics}
          tags={personalTopics.map((t) => ({ value: t.id, label: t.keyword, count: t.score }))}
          maxCols={4}
        />
      ) : (
        /* 无推荐 */
        <div className="text-center py-6">
          <p className="text-xs text-text-tertiary">暂无个人推荐</p>
          <p className="text-[10px] text-text-tertiary mt-0.5">完成 Screen0 诊断后可获得专属推荐</p>
        </div>
      )}

      {/* 选中的推荐项快捷操作 */}
      {selectedTopics.length > 0 && (
        <div className="mt-3 flex gap-2">
          <button
            className="flex-1 py-2 rounded-xl bg-brand text-white text-xs font-semibold hover:brightness-110 transition-colors"
            onClick={() => onConfirm(selectedTopics)}
          >✓ 采纳并进入生产</button>
          <button
            className="px-4 py-2 rounded-xl border border-gray-200 dark:border-gray-600 text-text-secondary text-xs hover:text-brand transition-colors"
            onClick={() => setSelectedTopics([])}
          >清空</button>
        </div>
      )}
    </div>
  )
}
