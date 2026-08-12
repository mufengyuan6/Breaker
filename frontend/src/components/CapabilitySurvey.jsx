import { useState, useImperativeHandle, forwardRef } from 'react'
import PhaseHint from './PhaseHint'
import BallTagCloud from './BallTagCloud'

// CapabilitySurvey — 能力问询（Q1-Q3渐进式），Screen0 核心组件
const INTEREST_TAGS = [
  { value: 'ai_tool', label: 'AI 工具', count: 2300 },
  { value: 'tutorial', label: '教程攻略', count: 1800 },
  { value: 'lifestyle', label: '生活方式', count: 1500 },
  { value: 'tech_news', label: '科技资讯', count: 1200 },
  { value: 'comparison', label: '对比评测', count: 980 },
  { value: 'insight', label: '深度分析', count: 870 },
  { value: 'game', label: '游戏', count: 760 },
  { value: 'travel', label: '旅行', count: 650 },
  { value: 'food', label: '美食', count: 580 },
  { value: 'fashion', label: '时尚', count: 510 },
  { value: 'fitness', label: '健身', count: 480 },
  { value: 'finance', label: '财经', count: 420 },
]

const CapabilitySurvey = forwardRef(function CapabilitySurvey({ modelValue = {}, onUpdateModelValue, onComplete }, ref) {
  const [step, setStep] = useState(1) // 1 | 2 | 3 | 'done'
  const [hasExperience, setHasExperience] = useState(false)
  const [accountAnswer, setAccountAnswer] = useState('')
  const [selectedTags, setSelectedTags] = useState([])

  const hasExpClass = hasExperience
    ? 'border-brand bg-brand text-white'
    : 'border-gray-200 dark:border-gray-600 text-text-secondary hover:border-brand/50'

  const noExpClass =
    step === 2 && !hasExperience
      ? 'border-brand bg-brand text-white'
      : 'border-gray-200 dark:border-gray-600 text-text-secondary hover:border-brand/50'

  const hasAcctClass =
    accountAnswer === 'has_account'
      ? 'border-green-500 bg-green-500 text-white'
      : 'border-gray-200 dark:border-gray-600 text-text-secondary hover:border-green-500/50'

  const newAcctClass =
    accountAnswer === 'new_account'
      ? 'border-blue-500 bg-blue-500 text-white'
      : 'border-gray-200 dark:border-gray-600 text-text-secondary hover:border-blue-500/50'

  function answer(type) {
    if (type === 'has_exp' || type === 'no_exp') {
      const exp = type === 'has_exp'
      setHasExperience(exp)
      setStep(2)
      onUpdateModelValue?.({ ...modelValue, hasExperience: exp, step: 2 })
      return
    }

    if (type === 'has_account' || type === 'new_account') {
      setAccountAnswer(type)
      if (type === 'new_account') setStep(3)
      onUpdateModelValue?.({ ...modelValue, accountAnswer: type, step: step })
      return
    }
  }

  function onTagSelect({ selected }) {
    onUpdateModelValue?.({ ...modelValue, tags: selected, step })
  }

  useImperativeHandle(ref, () => ({
    getResult: () => ({
      hasExperience,
      accountAnswer,
      tags: selectedTags,
      stage:
        accountAnswer === 'has_account'
          ? 1
          : accountAnswer === 'new_account'
            ? 2
            : selectedTags.length >= 2
              ? 3
              : 3,
    }),
  }))

  return (
    <div className="capability-survey">
      {/* Q1: 经验问询 */}
      {step === 1 && (
        <div className="text-center">
          <h2 className="text-lg font-bold text-text-primary mb-2">认识你</h2>
          <p className="text-sm text-text-secondary mb-6">你之前有过博主/发布经验吗？</p>
          <div className="flex gap-3 justify-center">
            <button
              className={`px-8 py-4 rounded-2xl border-2 text-sm font-semibold transition-all active:scale-95 ${hasExpClass}`}
              onClick={() => answer('has_exp')}
            >
              有经验
            </button>
            <button
              className={`px-8 py-4 rounded-2xl border-2 text-sm font-semibold transition-all active:scale-95 ${noExpClass}`}
              onClick={() => answer('no_exp')}
            >
              没有经验
            </button>
          </div>
        </div>
      )}

      {/* Q2: 有经验 → 账号状态 */}
      {step === 2 && hasExperience && (
        <div className="text-center">
          <h2 className="text-lg font-bold text-text-primary mb-2">有账号吗？</h2>
          <p className="text-sm text-text-secondary mb-2">粉丝量级多少？</p>
          <div className="flex gap-3 justify-center mb-4">
            <button
              className={`px-6 py-3 rounded-2xl border-2 text-sm font-semibold transition-all active:scale-95 ${hasAcctClass}`}
              onClick={() => answer('has_account')}
            >
              有账号
            </button>
            <button
              className={`px-6 py-3 rounded-2xl border-2 text-sm font-semibold transition-all active:scale-95 ${newAcctClass}`}
              onClick={() => answer('new_account')}
            >
              新账号
            </button>
          </div>
          {/* Real-time phase hint */}
          {accountAnswer && <PhaseHint stage={accountAnswer === 'has_account' ? 1 : 2} />}
        </div>
      )}

      {/* Q3: 无经验 → 兴趣定位 */}
      {step === 2 && !hasExperience && (
        <div className="text-center">
          <h2 className="text-lg font-bold text-text-primary mb-2">你的兴趣</h2>
          <p className="text-sm text-text-secondary mb-4">喜欢什么？爱看什么？想做什么？（可多选）</p>
          <BallTagCloud
            modelValue={selectedTags}
            onUpdateModelValue={setSelectedTags}
            tags={INTEREST_TAGS}
            maxCols={4}
            onSelect={onTagSelect}
          />
          {selectedTags.length >= 2 && <PhaseHint stage={3} />}
        </div>
      )}

      {/* 完整输出 */}
      {step === 'done' && (
        <div className="text-center text-xs text-text-tertiary mt-2">诊断完成 → 进入下一阶段</div>
      )}
    </div>
  )
})

export default CapabilitySurvey
