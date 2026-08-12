import { useState, useEffect } from 'react'
import { createPortal } from 'react-dom'
import { reviewsApi } from '@/api/reviews'
import BreakerIcon from './BreakerIcon'

// LineageTrace — 生产溯源弹窗：4 阶段血缘链（选题→素材→渲染→质检）
const PHASE_NAMES = ['选题解构', '素材与分镜', '画面生成', '质量校验']

const PHASE_DOT_COLORS = ['bg-brand', 'bg-accent', 'bg-warning', 'bg-success']

const PHASE_LABEL_CLASSES = [
  'bg-brand/10 text-brand-dark dark:text-brand',
  'bg-accent/10 text-accent',
  'bg-warning/10 text-warning-dark',
  'bg-success/10 text-success',
]

export default function LineageTrace({ visible = false, taskId = '', topicKeyword = '', onClose }) {
  const [isLoading, setIsLoading] = useState(false)
  const [records, setRecords] = useState(null)
  const [totalSteps, setTotalSteps] = useState(0)

  useEffect(() => {
    let cancelled = false
    if (visible && taskId) {
      setIsLoading(true)
      setRecords(null)
      setTotalSteps(0)
      ;(async () => {
        try {
          const res = await reviewsApi.getLineage(taskId)
          if (cancelled) return
          setRecords(res?.records || [])
          setTotalSteps(res?.total_steps || res?.records?.length || 0)
        } catch {
          if (cancelled) return
          setRecords([])
          setTotalSteps(0)
        } finally {
          if (!cancelled) setIsLoading(false)
        }
      })()
    }
    return () => {
      cancelled = true
    }
  }, [visible, taskId])

  if (!visible) return null

  function phaseDotClass(idx) {
    return PHASE_DOT_COLORS[idx % PHASE_DOT_COLORS.length]
  }

  function phaseLabelClass(idx) {
    return PHASE_LABEL_CLASSES[idx % PHASE_LABEL_CLASSES.length]
  }

  function engineIcon(engine) {
    if (/remotion/i.test(engine)) return 'film'
    if (/vimax/i.test(engine)) return 'play'
    return 'clipboard'
  }

  function simplifyInputs(inputs) {
    if (!inputs) return {}
    // 过滤掉过长的 raw 值，只保留关键引用
    const simplified = {}
    for (const [k, v] of Object.entries(inputs)) {
      if (typeof v === 'string' && v.length > 50) {
        simplified[k] = `${v.slice(0, 47)}...`
      } else {
        simplified[k] = v
      }
    }
    return simplified
  }

  function truncate(s, max) {
    if (!s) return '-'
    return s.length > max ? `${s.slice(0, max - 1)}…` : s
  }

  return createPortal(
    <div className="modal-fade fixed inset-0 z-50 flex items-center justify-center">
      {/* 遮罩 */}
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose} />

      {/* 弹窗主体 */}
      <div className="relative bg-white dark:bg-gray-800 rounded-2xl shadow-2xl w-[480px] max-w-[92vw] max-h-[85vh] overflow-hidden flex flex-col modal-slide">
        {/* 头部 */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 dark:border-gray-700 shrink-0">
          <div>
            <h2 className="font-display text-lg text-text-primary">生产溯源</h2>
            <p className="text-xs text-text-tertiary mt-0.5">{taskId}</p>
          </div>
          <button
            className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors text-text-tertiary"
            onClick={onClose}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2">
              <line x1="3" y1="3" x2="13" y2="13" />
              <line x1="13" y1="3" x2="3" y2="13" />
            </svg>
          </button>
        </div>

        {/* 内容：4 阶段血缘链 */}
        <div className="px-5 py-5 flex-1 overflow-y-auto">
          {/* 加载中 */}
          {isLoading && (
            <div className="flex items-center justify-center py-12">
              <div className="w-6 h-6 rounded-full border-2 border-brand border-t-transparent animate-spin" />
              <span className="ml-3 text-sm text-text-secondary">加载溯源数据...</span>
            </div>
          )}

          {/* 空状态 */}
          {!isLoading && (!records || records.length === 0) && (
            <div className="text-center py-12">
              <p className="text-text-tertiary text-sm">暂无溯源数据</p>
              <p className="text-text-tertiary text-xs mt-1">该内容可能在生产阶段之前创建</p>
            </div>
          )}

          {/* 血缘管道 */}
          {!isLoading && records && records.length > 0 && (
            <div className="relative">
              {/* 垂直连接线 */}
              <div className="absolute left-[15px] top-8 bottom-4 w-0.5 bg-gray-200 dark:bg-gray-600" />

              {records.map((rec, idx) => {
                const inputs = simplifyInputs(rec.inputs)
                const metaEntries = rec.metadata && Object.keys(rec.metadata).length ? Object.entries(rec.metadata) : []
                return (
                  <div key={idx} className="relative mb-5 last:mb-0">
                    {/* 节点圆点 */}
                    <div
                      className={`absolute left-0 top-2 w-[30px] h-[30px] rounded-full flex items-center justify-center shrink-0 ${phaseDotClass(idx)}`}
                    >
                      <span className="text-[11px] font-bold text-white">{idx + 1}</span>
                    </div>

                    {/* 节点卡片 */}
                    <div className="ml-11 bg-gray-50 dark:bg-gray-750 rounded-xl p-4 border border-gray-100 dark:border-gray-700">
                      {/* 阶段标题 */}
                      <div className="flex items-center gap-2 mb-2">
                        <span className={`text-xs font-bold px-1.5 py-0.5 rounded ${phaseLabelClass(idx)}`}>
                          P{rec.phase || idx + 1}
                        </span>
                        <span className="text-sm font-medium text-text-primary">{rec.step || PHASE_NAMES[idx]}</span>
                        {rec.metadata?.render_engine && (
                          <span className="text-[11px] text-text-tertiary ml-auto">
                            <BreakerIcon name={engineIcon(rec.metadata.render_engine)} size="xs" />{' '}
                            {rec.metadata.render_engine}
                          </span>
                        )}
                      </div>

                      {/* 输入 / 输出 */}
                      <div className="grid grid-cols-2 gap-2 text-[12px]">
                        <div>
                          <span className="text-text-tertiary block mb-0.5">← 输入</span>
                          <div className="space-y-0.5">
                            {Object.entries(inputs).map(([k, v]) => (
                              <span
                                key={k}
                                className="inline-block bg-gray-100 dark:bg-gray-700 rounded px-1.5 py-0.5 text-text-secondary mr-1 mb-0.5"
                              >
                                {k}: {truncate(String(v), 20)}
                              </span>
                            ))}
                          </div>
                        </div>
                        <div>
                          <span className="text-text-tertiary block mb-0.5">→ 产出</span>
                          <span className="inline-block bg-brand/10 text-brand-dark dark:text-brand rounded px-1.5 py-0.5">
                            {truncate(rec.output || '', 24)}
                          </span>
                        </div>
                      </div>

                      {/* 元数据标签 */}
                      {metaEntries.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {metaEntries.map(([k, v]) => (
                            <span
                              key={k}
                              className="text-[10px] px-1.5 py-0.5 rounded bg-white dark:bg-gray-700 text-text-tertiary border border-gray-100 dark:border-gray-600"
                            >
                              {k}: {v}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* 底部：总步数 */}
        {records && records.length > 0 && (
          <div className="px-5 py-3 border-t border-gray-100 dark:border-gray-700 shrink-0 flex items-center justify-between">
            <span className="text-xs text-text-tertiary">
              共 {totalSteps || records.length} 步 · 数据源 → 脚本 → 渲染 → 质检
            </span>
            <button className="text-xs text-brand font-medium hover:underline" onClick={onClose}>
              关闭
            </button>
          </div>
        )}
      </div>
    </div>,
    document.body
  )
}
