import { useState, useRef } from 'react'

// SwipeCard — 滑卡互动（喜欢/跳过/不喜欢 + 触摸滑动）
export default function SwipeCard({ card, onLike, onDislike, onSkip, onNext }) {
  const [swipeDirection, setSwipeDirection] = useState(null)
  const touchStartX = useRef(0)
  const touchDeltaX = useRef(0)

  const cardClass = swipeDirection === 'left' ? 'swipe-left' : swipeDirection === 'right' ? 'swipe-right' : ''

  const categoryBadge = (() => {
    const map = {
      ai_tool: 'bg-brand/10 text-brand',
      hot_topic: 'bg-accent/10 text-accent',
      analysis: 'bg-purple-100 text-purple-700',
      data_story: 'bg-success/10 text-success',
      comparison: 'bg-warning/10 text-warning',
    }
    return map[card.category] || 'bg-gray-100 text-text-secondary'
  })()

  function handleLike() {
    setSwipeDirection('right')
    onLike?.(card)
    setTimeout(() => onNext?.(), 300)
  }

  function handleDislike() {
    setSwipeDirection('left')
    onDislike?.(card)
    setTimeout(() => onNext?.(), 300)
  }

  function handleSkip() {
    onSkip?.(card)
    setTimeout(() => onNext?.(), 100)
  }

  function onTouchStart(e) {
    touchStartX.current = e.touches[0].clientX
  }

  function onTouchMove(e) {
    touchDeltaX.current = e.touches[0].clientX - touchStartX.current
  }

  function onTouchEnd() {
    if (Math.abs(touchDeltaX.current) > 80) {
      if (touchDeltaX.current > 0) {
        handleLike()
      } else {
        handleDislike()
      }
    }
    touchDeltaX.current = 0
  }

  return (
    <div
      className={`swipe-card relative w-full max-w-sm mx-auto rounded-lg shadow-md overflow-hidden cursor-grab active:cursor-grabbing select-none ${cardClass}`}
      onTouchStart={onTouchStart}
      onTouchMove={onTouchMove}
      onTouchEnd={onTouchEnd}
    >
      {/* 卡片正面 */}
      <div className="card-front bg-surface-light dark:bg-surface-dark p-6">
        <div className="mb-4">
          <span className={`inline-block px-2 py-1 rounded-sm text-xs font-medium ${categoryBadge}`}>
            {card.category || '推荐'}
          </span>
        </div>
        <h3 className="font-display text-xl text-text-primary mb-2">{card.title}</h3>
        <p className="text-sm text-text-secondary line-clamp-3">{card.description}</p>
        {card.preview_image && (
          <div className="mt-4">
            <img src={card.preview_image} alt={card.title} className="w-full h-40 object-cover rounded-md" />
          </div>
        )}
      </div>

      {/* 操作按钮 */}
      <div className="flex items-center justify-center gap-4 p-4 bg-surface-light dark:bg-surface-dark border-t border-border">
        <button
          className="flex items-center gap-1 px-4 py-2 rounded-md text-sm font-medium text-error hover:bg-red-50 transition-colors animate-btn-press"
          onClick={handleDislike}
        >
          👎 不喜欢
        </button>
        <button
          className="flex items-center gap-1 px-4 py-2 rounded-md text-sm font-medium text-text-secondary hover:bg-gray-50 transition-colors animate-btn-press"
          onClick={handleSkip}
        >
          跳过
        </button>
        <button
          className="flex items-center gap-1 px-4 py-2 rounded-md text-sm font-medium text-success hover:bg-green-50 transition-colors animate-btn-press"
          onClick={handleLike}
        >
          👍 喜欢
        </button>
      </div>
    </div>
  )
}
