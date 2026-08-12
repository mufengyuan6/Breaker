import { useEffect, useState } from 'react'
import { topicsApi } from '@/api/topics'
import BreakerIcon from './BreakerIcon.jsx'

function statusIcon(status) {
  const map = { ok: 'check', degraded: 'alert', tripped: 'x' }
  return map[status] || 'alert'
}

function statusStyle(status) {
  const map = {
    ok: 'bg-emerald-50 dark:bg-emerald-900/20 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800',
    degraded: 'bg-amber-50 dark:bg-amber-900/20 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800',
    tripped: 'bg-red-50 dark:bg-red-900/20 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-800',
  }
  return map[status] || map.ok
}

function sourceTooltip(source) {
  const parts = [`${source.name} — ${source.status === 'ok' ? '正常' : source.status === 'degraded' ? '降级中' : '已熔断'}`]
  if (source.circuit) parts.push(`熔断器: ${source.circuit}`)
  if (source.last_call_latency_ms) parts.push(`延迟: ${source.last_call_latency_ms}ms`)
  if (source.failure_count) parts.push(`失败次数: ${source.failure_count}`)
  return parts.join(' · ')
}

export default function DataSourceStatusBar() {
  const [sources, setSources] = useState([])

  useEffect(() => {
    async function fetchSources() {
      try {
        const res = await topicsApi.getDataSources()
        setSources(res.data?.sources || [])
      } catch {
        // 静默降级 — 不阻断 Screen1 主流程
        setSources([])
      }
    }
    fetchSources()
  }, [])

  if (sources.length === 0) return null

  const okCount = sources.filter((s) => s.status === 'ok').length
  const degradedCount = sources.filter((s) => s.status === 'degraded' || s.status === 'tripped').length
  const overallOk = degradedCount === 0

  return (
    <div className="data-source-bar mb-4 bg-white dark:bg-gray-800 rounded-xl border border-gray-100 dark:border-gray-700 px-3 py-2">
      {/* 头部行 */}
      <div className="flex items-center justify-between mb-1">
        <span className="flex items-center gap-1.5 text-xs font-medium text-text-secondary">
          <BreakerIcon name="signal" size="xs" />
          <span>数据源</span>
          <span className="text-[10px] text-text-tertiary">
            {okCount}/{sources.length} 正常
          </span>
        </span>
        {/* 脉冲动画点 */}
        <span className={`inline-block w-1.5 h-1.5 rounded-full ${overallOk ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400 animate-pulse'}`} />
      </div>

      {/* 数据源列表 */}
      <div className="flex flex-wrap gap-1.5">
        {sources.map((source) => (
          <span
            key={source.name}
            className={`source-item inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] transition-colors cursor-default ${statusStyle(source.status)}`}
            title={sourceTooltip(source)}
          >
            <BreakerIcon name={statusIcon(source.status)} size="xs" className="status-icon" />
            <span>{source.name}</span>
            {source.status !== 'ok' && <span className="text-[9px] opacity-75">({source.failure_count})</span>}
          </span>
        ))}
      </div>

      {/* 降级警告 */}
      {degradedCount > 0 && (
        <p className="mt-1.5 text-[10px] text-amber-500 dark:text-amber-400">
          <BreakerIcon name="alert" size="xs" /> {degradedCount} 个数据源降级，部分选题可能延迟更新
        </p>
      )}
    </div>
  )
}
