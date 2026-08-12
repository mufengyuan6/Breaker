import { useState, useEffect, useImperativeHandle, forwardRef } from 'react'
import api from '@/api/client'

// 视频生成配置状态 — 展示已配置/未配置 + 各厂家 Key 状态
const VideoGenStatus = forwardRef(function VideoGenStatus(_props, ref) {
  const [status, setStatus] = useState({
    configured: false,
    backend: 'generic',
    providers: [],
    hint: '',
  })

  async function load() {
    try {
      const data = await api.get('/video/status')
      setStatus({
        configured: !!data.configured,
        backend: data.backend || 'generic',
        providers: data.providers || [],
        hint: data.hint || '',
      })
    } catch {
      setStatus({
        configured: false,
        backend: 'generic',
        providers: [],
        hint: '无法读取视频生成配置状态。',
      })
    }
  }

  useEffect(() => {
    load()
  }, [])

  useImperativeHandle(ref, () => ({ reload: load }))

  const defaultReadyName = (() => {
    const ready = status.providers.find((p) => p.enabled && p.key_present)
    return ready ? ready.display_name : '—'
  })()

  return (
    <div
      className={`rounded-xl border p-3 text-xs ${
        status.configured
          ? 'bg-emerald-50 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800'
          : 'bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-800'
      }`}
    >
      <div className="flex items-center gap-1.5 mb-2">
        <span
          className={`w-2 h-2 rounded-full ${status.configured ? 'bg-emerald-500' : 'bg-amber-500'}`}
        />
        <span className="font-semibold text-text-primary">视频生成设置</span>
        <span
          className={`ml-auto font-medium ${
            status.configured ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
          }`}
        >
          {status.configured ? '已配置' : '未配置'}
        </span>
      </div>

      <ul className="space-y-1">
        {status.providers.map((p) => (
          <li
            key={p.id}
            className={`flex items-center justify-between ${p.enabled ? '' : 'opacity-50'}`}
          >
            <span className="text-text-secondary">{p.display_name}</span>
            <span className="flex items-center gap-1">
              {!p.enabled ? (
                <span className="text-text-tertiary text-[10px]">关闭</span>
              ) : (
                <span
                  className={`font-medium ${
                    p.key_present ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
                  }`}
                >
                  {p.key_present ? '✓ Key' : '✗ 无Key'}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>

      {!status.configured ? (
        <p className="mt-2 text-[10px] text-amber-700 dark:text-amber-300 leading-relaxed">
          {status.hint}
        </p>
      ) : (
        <p className="mt-2 text-[10px] text-emerald-700 dark:text-emerald-300">
          默认厂家：{defaultReadyName}，确认视频将调用真实生成。
        </p>
      )}
    </div>
  )
})

export default VideoGenStatus
