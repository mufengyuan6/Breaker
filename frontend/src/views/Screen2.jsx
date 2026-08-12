import { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueueStore } from '@/stores/queue'
import { useAppStore } from '@/stores/app'
import PageDecor from '@/components/PageDecor.jsx'
import ModelMarket from '@/components/ModelMarket.jsx'
import VideoGenStatus from '@/components/VideoGenStatus.jsx'
import AudioDrivenTimeline from '@/components/AudioDrivenTimeline.jsx'
import DirectorEdit from '@/components/DirectorEdit.jsx'
import BreakerIcon from '@/components/BreakerIcon.jsx'
import { productionsApi } from '@/api/productions'
import api from '@/api/client'

const CONTENT_TYPE_ENTRIES = [
  { value: 'video', label: '视频' },
  { value: 'image', label: '图文' },
  { value: 'text', label: '文案' },
]

const TYPE_THEMES = {
  video: {
    label: '视频', hint: '16:9 · 时间轴 · Director',
    tabActive: 'bg-white text-violet-700 shadow-sm dark:bg-gray-700 dark:text-violet-300',
    dot: 'bg-violet-500',
    itemActive: 'bg-violet-50 border-violet-200 dark:bg-violet-950/40 dark:border-violet-800',
    primaryBtn: 'bg-violet-600 hover:bg-violet-500',
    sopActive: 'bg-violet-600 text-white',
    sopDone: 'bg-violet-50 text-violet-700 dark:bg-violet-950/50 dark:text-violet-300',
    sopIdle: 'bg-gray-100 text-text-tertiary dark:bg-gray-800',
    toolTitle: 'Director',
  },
  image: {
    label: '图文', hint: '竖版封面 · 拼贴 · 配文',
    tabActive: 'bg-white text-rose-700 shadow-sm dark:bg-gray-700 dark:text-rose-300',
    dot: 'bg-rose-500',
    itemActive: 'bg-rose-50 border-rose-200 dark:bg-rose-950/40 dark:border-rose-800',
    primaryBtn: 'bg-rose-500 hover:bg-rose-400',
    sopActive: 'bg-rose-500 text-white',
    sopDone: 'bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300',
    sopIdle: 'bg-gray-100 text-text-tertiary dark:bg-gray-800',
    toolTitle: '图文工具',
  },
  text: {
    label: '文案', hint: '文档 · 大纲 · 润色',
    tabActive: 'bg-white text-emerald-700 shadow-sm dark:bg-gray-700 dark:text-emerald-300',
    dot: 'bg-emerald-500',
    itemActive: 'bg-emerald-50 border-emerald-200 dark:bg-emerald-950/40 dark:border-emerald-800',
    primaryBtn: 'bg-emerald-600 hover:bg-emerald-500',
    sopActive: 'bg-emerald-600 text-white',
    sopDone: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300',
    sopIdle: 'bg-gray-100 text-text-tertiary dark:bg-gray-800',
    toolTitle: '写作工具',
  },
}

const SOP_STEPS = {
  video: [
    { key: 'script', label: '脚本' },
    { key: 'tts', label: '配音' },
    { key: 'storyboard', label: '分镜' },
    { key: 'render', label: '合成' },
  ],
  image: [
    { key: 'it1', label: '策略' },
    { key: 'it2', label: '大纲' },
    { key: 'it3', label: '生图' },
    { key: 'it4', label: '配文' },
    { key: 'it5', label: '校验' },
  ],
  text: [
    { key: 'c1', label: '模板' },
    { key: 'c2', label: '正文' },
    { key: 'c3', label: '精修' },
    { key: 'c4', label: '出口' },
  ],
}

const DEFAULT_CLIPS = [
  { duration: 8, audioDur: 6.5, buffer: 1.5, text: '开场钩子', type: 'hook', widthPercent: 18 },
  { duration: 12, audioDur: 10, buffer: 2, text: '痛点展开', type: 'pain', widthPercent: 27 },
  { duration: 14, audioDur: 12, buffer: 2, text: '方案演示', type: 'solution', widthPercent: 31 },
  { duration: 11, audioDur: 9, buffer: 2, text: '案例收口', type: 'case', widthPercent: 24 },
]

const IMAGE_STYLES_MAP = {
  清透: 'bg-gradient-to-br from-sky-400 via-rose-300 to-amber-200',
  胶片: 'bg-gradient-to-br from-amber-700 via-orange-500 to-yellow-600',
  极简: 'bg-gradient-to-br from-slate-500 via-gray-400 to-zinc-300',
  赛博: 'bg-gradient-to-br from-fuchsia-600 via-violet-700 to-cyan-500',
}

const STATUS_DOT = {
  active: 'bg-emerald-500', producing: 'bg-emerald-500', approved: 'bg-emerald-500',
  completed: 'bg-blue-500', queued: 'bg-gray-300', failed: 'bg-red-400',
}

const STATUS_LABEL = {
  active: '进行中', producing: '生产中', approved: '已通过',
  completed: '已完成', queued: '排队', failed: '失败',
}

export default function Screen2() {
  const navigate = useNavigate()
  const queueStore = useQueueStore()
  const appStore = useAppStore()

  const [activeContentType, setActiveContentType] = useState('video')
  const [selectedProdId, setSelectedProdId] = useState(null)
  const [directorThinking, setDirectorThinking] = useState(false)
  const [editHistory, setEditHistory] = useState([])
  const [selectedVideoModel, setSelectedVideoModel] = useState('kling')
  const [videoConfigured, setVideoConfigured] = useState(false)
  const [handoverState, setHandoverState] = useState('draft_pending')
  const [tokenUsage] = useState({ used: 12500, remaining: 37500, percent: 25 })

  // Image state
  const [imageSlots, setImageSlots] = useState([
    { page_id: 'p0', label: '封面', ready: true },
    { page_id: 'p1', label: '图 2', ready: true },
    { page_id: 'p2', label: '图 3', ready: false },
    { page_id: 'p3', label: '图 4', ready: false },
  ])
  const [imageCaption, setImageCaption] = useState('3 个 AI 工具让起号效率翻倍——今天实测下来最稳的组合，收藏备用。')
  const [imageTags, setImageTags] = useState(['AI工具', '起号', '效率', '干货'])
  const [imageRatio, setImageRatio] = useState('3:4')
  const [imageStyle, setImageStyle] = useState('清透')
  const [selectedPageId, setSelectedPageId] = useState(null)
  const [imageCmd, setImageCmd] = useState('')
  const [imageChat, setImageChat] = useState([{ role: 'ai', text: '可以说：重做封面、配文更口语、确认大纲。' }])

  // Text state
  const [textDraft, setTextDraft] = useState('标题：3 个 AI 工具，把起号从「猜」变成「算」\n\n开头：你是不是也卡在选题上刷半小时还没发？\n\n正文：第一，用数据先筛信号；第二，用模板压低制作成本；第三，用复盘闭环迭代。\n\n结尾：收藏这份清单，明天直接开干。')
  const [textOutline, setTextOutline] = useState(['钩子：痛点提问', '工具 1 + 场景', '工具 2 + 场景', '工具 3 + 场景', 'CTA：收藏/关注'])
  const [textTitleVariants, setTextTitleVariants] = useState([])
  const [textCompliance, setTextCompliance] = useState({ pass: true, hits: [] })
  const [textTone, setTextTone] = useState('干货')
  const [textPlatform, setTextPlatform] = useState('小红书')
  const [textCmd, setTextCmd] = useState('')
  const [textChat, setTextChat] = useState([{ role: 'ai', text: '可以说：开头更抓人、压缩到 300 字、加金句收尾、刷新出口包。' }])

  const wsConnections = useRef({})

  const typeTheme = TYPE_THEMES[activeContentType] || TYPE_THEMES.video
  const currentSopSteps = SOP_STEPS[activeContentType] || SOP_STEPS.video

  const activeProductions = queueStore.activeProductions
  const queuedProductions = queueStore.productionQueue
  const completedProductions = queueStore.completedProductions

  const allProductionsRaw = useMemo(() => [
    ...activeProductions, ...queuedProductions, ...completedProductions,
  ], [activeProductions, queuedProductions, completedProductions])

  const allProductions = useMemo(() => {
    return allProductionsRaw.filter((p) => {
      const pt = p.content_type || p.format || 'video'
      if (activeContentType === 'image') return pt === 'image' || pt === 'image_text'
      return pt === activeContentType
    })
  }, [allProductionsRaw, activeContentType])

  const selectedProd = useMemo(() => {
    if (!selectedProdId) return null
    return allProductions.find((p) => p.id === selectedProdId) || null
  }, [selectedProdId, allProductions])

  const typeCounts = useMemo(() => {
    const c = { video: 0, image: 0, text: 0 }
    allProductionsRaw.forEach((p) => {
      const t = p.content_type || p.format || 'video'
      if (t === 'image' || t === 'image_text') c.image++
      else if (t === 'text') c.text++
      else c.video++
    })
    return c
  }, [allProductionsRaw])

  const displayProgress = selectedProd?.progress ?? (activeContentType === 'video' ? 42 : activeContentType === 'image' ? 55 : 30)
  const displayTopic = selectedProd?.topic_keyword || `${typeTheme.label}演示选题`
  const displayPhaseLabel = selectedProd?.phase
    ? phaseLabel(selectedProd.phase, activeContentType)
    : activeContentType === 'video' ? 'TTS配音' : activeContentType === 'image' ? '素材准备' : '写作生成'

  const audioTimelineClips = useMemo(() => {
    const fromProd = selectedProd?.timeline_clips
    if (Array.isArray(fromProd) && fromProd.length) return fromProd
    return DEFAULT_CLIPS
  }, [selectedProd])

  const audioTotalDuration = useMemo(() =>
    audioTimelineClips.reduce((s, c) => s + (c.duration || 0), 0),
    [audioTimelineClips]
  )

  const imageReadyCount = useMemo(() => imageSlots.filter((s) => s.ready).length, [imageSlots])
  const imageCoverGradient = IMAGE_STYLES_MAP[imageStyle] || IMAGE_STYLES_MAP['清透']

  const handoverText = {
    draft_pending: 'AI 主导草案',
    draft_confirmed: '你主导 · AI 待命',
    production_mode: '渲染中',
  }[handoverState] || 'AI 主导草案'

  function sopStepClass(i) {
    const total = currentSopSteps.length
    const progress = selectedProd?.progress ?? (activeContentType === 'text' ? 40 : 20)
    const activeIdx = Math.min(total - 1, Math.floor((progress / 100) * total))
    const done = selectedProd?.status === 'completed' || i < activeIdx
    const active = i === activeIdx
    if (done) return typeTheme.sopDone
    if (active) return typeTheme.sopActive
    return typeTheme.sopIdle
  }

  function phaseLabel(phase, ct) {
    const map = {
      'IT-1': '策略', 'IT-2': '大纲', 'IT-3': '生图', 'IT-4': '配文', 'IT-5': '校验',
      'C-1': '模板', 'C-2': '正文', 'C-3': '精修', 'C-4': '出口',
    }
    if (map[phase]) return map[phase]
    const m = {
      video: { phase1: '脚本生成', phase2: 'TTS配音', phase3: '分镜设计', phase4: '画面生成', phase5: '后期合成', phase6: '完成' },
      image: { phase1: '素材准备', phase2: '图文合成', phase3: '完成' },
      text: { phase1: '写作生成', phase2: '润色', phase3: '完成' },
    }
    return m[ct]?.[phase] || phase
  }

  function statusDot(status) { return STATUS_DOT[status] || 'bg-gray-300' }
  function statusLabel(status) { return STATUS_LABEL[status] || status }

  const selectProduction = useCallback((prod) => {
    setSelectedProdId(prod.id)
    const t = prod.content_type || prod.format
    if (t === 'video' || t === 'image' || t === 'image_text' || t === 'text') {
      setActiveContentType(t === 'image_text' ? 'image' : t)
    }
    if (prod.handover) setHandoverState(prod.handover)
  }, [])

  const onDirectorSend = useCallback(async ({ instruction }) => {
    const cmd = (instruction || '').trim()
    if (!cmd) return
    setDirectorThinking(true)
    const prodId = selectedProd?.id || selectedProd?.production_id || ''
    let msg = simulateAiResponse(cmd)
    try {
      if (prodId && !String(prodId).startsWith('mock_')) {
        const res = await productionsApi.directorEdit(prodId, cmd)
        msg = res?.message || msg
      }
    } catch (e) {
      console.warn('director API failed:', e?.message || e)
    }
    const editType = cmd.includes('换成') || cmd.includes('替换') ? 'replace'
      : cmd.includes('插入') || cmd.includes('加') ? 'insert'
      : cmd.includes('删') ? 'delete' : 'adjust'
    setEditHistory(prev => [...prev, {
      editId: `e_${Date.now()}`, type: editType, clipIndex: 1,
      instruction: cmd, old: '原片段…', new: msg.slice(0, 40),
      confirmed: false, rejected: false,
    }])
    setDirectorThinking(false)
  }, [selectedProd])

  const onDirectorUndo = useCallback(() => {
    setEditHistory(prev => prev.slice(0, -1))
  }, [])

  const onConfirmEdit = useCallback((edit) => {
    setEditHistory(prev => prev.map(e => e.editId === edit.editId ? { ...e, confirmed: true } : e))
  }, [])

  const onRejectEdit = useCallback((edit) => {
    setEditHistory(prev => prev.map(e => e.editId === edit.editId ? { ...e, rejected: true } : e))
  }, [])

  function simulateAiResponse(cmd) {
    if (cmd.includes('替换') || cmd.includes('换成')) return '已定位片段，局部重生成中…'
    if (cmd.includes('插入') || cmd.includes('加')) return '已插入新片段位置…'
    if (cmd.includes('删') || cmd.includes('去掉')) return '已标记删除，时间轴将压缩。'
    if (cmd.includes('节奏') || cmd.includes('快慢')) return '已调整节奏参数。'
    return '收到指令，正在分析时间轴…'
  }

  async function confirmDraft(prod) {
    const prodId = prod?.id || prod?.production_id || ''
    setHandoverState('draft_confirmed')
  }

  function previewAudio() {}
  function onPause(prod) { prod.status = 'queued' }
  function onDiscard(prod) {
    queueStore.failProduction(prod.id)
    if (selectedProdId === prod.id) setSelectedProdId(null)
  }
  function onSelectClip(clip) {}
  function onVideoModelChange(model) { setSelectedVideoModel(model) }

  // Image commands
  function sendImageCmd(cmd) {
    const text = (cmd || '').trim()
    if (!text) return
    setImageChat(prev => [...prev, { role: 'user', text }])
    setImageCmd('')
    if (text.includes('暖') || text.includes('色')) {
      setImageStyle('胶片')
      setImageChat(prev => [...prev, { role: 'ai', text: '已切到胶片暖色，预览已更新。' }])
    } else if (text.includes('口语') || text.includes('配文')) {
      setImageCaption('实测！这 3 个 AI 工具真的能把起号从「瞎猜」变成「有数可算」。')
      setImageChat(prev => [...prev, { role: 'ai', text: '配文已改成口语版。' }])
    } else {
      setImageChat(prev => [...prev, { role: 'ai', text: `已按「${text}」调整。` }])
    }
  }

  // Text commands
  function sendTextCmd(cmd) {
    const text = (cmd || '').trim()
    if (!text) return
    setTextChat(prev => [...prev, { role: 'user', text }])
    setTextCmd('')
    if (text.includes('开头') || text.includes('抓人')) {
      setTextDraft(prev => prev.replace(/^开头：.*$/m, '开头：别再「感觉」选题了——用数据，3 分钟定方向。'))
      setTextChat(prev => [...prev, { role: 'ai', text: '开头已改成数据钩子。' }])
    } else if (text.includes('小红书') || text.includes('口语')) {
      setTextTone('口语')
      setTextPlatform('小红书')
      setTextChat(prev => [...prev, { role: 'ai', text: '已切换口语 + 小红书。' }])
    } else if (text.includes('300') || text.includes('压缩')) {
      setTextDraft('3 个 AI 工具把起号从「猜」变成「算」：\n1) 数据筛信号 2) 模板降本 3) 复盘闭环。\n收藏，明天直接开干。')
      setTextChat(prev => [...prev, { role: 'ai', text: '已压缩为短版。' }])
    } else {
      setTextChat(prev => [...prev, { role: 'ai', text: `已按「${text}」调整。` }])
    }
  }

  function polishText() {
    setTextDraft(prev => prev.replace(/^标题：/, `【${textPlatform}·${textTone}】`))
    setTextChat(prev => [...prev, { role: 'ai', text: `已按「${textTone}」适配 ${textPlatform} 润色。` }])
  }

  // WS
  function wsUrl() {
    const loc = window.location
    const protocol = loc.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${protocol}//${loc.host}/ws/productions/`
  }

  function connectWS(prodId) {
    if (wsConnections.current[prodId]) return
    const ws = new WebSocket(wsUrl() + prodId)
    ws.onmessage = (e) => {
      let data
      try { data = JSON.parse(e.data) } catch { return }
      if (data.type === 'progress') {
        const prog = typeof data.overall_progress === 'number' ? data.overall_progress : data.progress
        queueStore.updateProgress(prodId, data.phase, prog)
      } else if (data.type === 'completed') {
        queueStore.completeProduction(prodId, data.result)
        if (selectedProdId === prodId) setHandoverState('production_mode')
      } else if (data.type === 'error' || data.type === 'cancelled') {
        queueStore.failProduction(prodId, data.error)
      }
    }
    ws.onerror = () => { delete wsConnections.current[prodId] }
    ws.onclose = () => { delete wsConnections.current[prodId] }
    wsConnections.current[prodId] = ws
  }

  function simulateLocalPipeline(prodId) {
    const phases = [
      { phase: 'phase1', inc: 15, ms: 2500 }, { phase: 'phase2', inc: 15, ms: 1500 },
      { phase: 'phase3', inc: 20, ms: 3000 }, { phase: 'phase4', inc: 30, ms: 5000 },
      { phase: 'phase5', inc: 10, ms: 1500 }, { phase: 'phase6', inc: 10, ms: 1000 },
    ]
    let prog = 0, idx = 0
    function step() {
      if (idx >= phases.length) {
        queueStore.completeProduction(prodId)
        if (selectedProdId === prodId) setHandoverState('production_mode')
        return
      }
      const p = phases[idx]
      prog += p.inc
      queueStore.updateProgress(prodId, p.phase, prog)
      idx++
      setTimeout(step, p.ms)
    }
    setTimeout(step, 500)
  }

  useEffect(() => {
    queueStore.fetchProductions().catch(() => {})
    api.get('/video/status').then((data) => setVideoConfigured(!!data.configured)).catch(() => setVideoConfigured(false))

    if (activeProductions.length === 0 && queuedProductions.length === 0) {
      const seeds = [
        { id: 'mock_video_' + Date.now(), topic_keyword: 'AI 工具推荐', format: 'video', content_type: 'video' },
        { id: 'mock_image_' + Date.now(), topic_keyword: '周末探店图文', format: 'image', content_type: 'image' },
        { id: 'mock_text_' + Date.now(), topic_keyword: '起号干货长文', format: 'text', content_type: 'text' },
      ]
      seeds.forEach((s, idx) => {
        queueStore.addToQueue({ ...s, topic_id: s.id, style: 'dynamic', status: 'queued', progress: 0 })
        if (idx === 0) {
          setTimeout(() => {
            queueStore.startProduction(s.id)
            simulateLocalPipeline(s.id)
          }, 500)
        }
      })
    }

    activeProductions.forEach((p) => {
      try { connectWS(p.id) } catch { simulateLocalPipeline(p.id) }
    })

    const first = allProductions[0] || activeProductions[0] || queuedProductions[0]
    if (first) setSelectedProdId(first.id)

    return () => {
      Object.values(wsConnections.current).forEach((ws) => ws.close())
    }
  }, [])

  useEffect(() => {
    setEditHistory([])
    const list = allProductions
    if (list.length > 0 && !selectedProdId) setSelectedProdId(list[0].id)
  }, [activeContentType])

  return (
    <PageDecor className="screen-2" data-page="production">
      <div className="min-h-screen pb-24" data-mode={activeContentType}>
        {/* 顶栏 */}
        <div className="px-4 pt-3 pb-2 border-b border-black/5 bg-white/90 dark:bg-gray-900/80 backdrop-blur sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <div className="inline-flex p-0.5 rounded-xl bg-gray-100 dark:bg-gray-800">
              {CONTENT_TYPE_ENTRIES.map((ct) => (
                <button
                  key={ct.value}
                  type="button"
                  className={`relative px-4 py-2 rounded-[10px] text-sm font-semibold transition-all ${
                    activeContentType === ct.value ? typeTheme.tabActive : 'text-text-secondary hover:text-text-primary'
                  }`}
                  onClick={() => setActiveContentType(ct.value)}
                >
                  {ct.label}
                  {typeCounts[ct.value] > 0 && (
                    <span className="ml-1.5 text-[10px] font-bold opacity-70">{typeCounts[ct.value]}</span>
                  )}
                </button>
              ))}
            </div>
            <div className="hidden sm:flex items-center gap-2 text-xs text-text-tertiary min-w-0">
              <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${typeTheme.dot}`} />
              <span className="truncate">{typeTheme.hint}</span>
            </div>
            <div className="ml-auto text-[11px] text-text-tertiary tabular-nums">
              Token {tokenUsage.used.toLocaleString()}
              <span className="opacity-50">/ {(tokenUsage.used + tokenUsage.remaining).toLocaleString()}</span>
            </div>
          </div>
        </div>

        {/* 三列 */}
        <div className="flex h-[calc(100vh-7.5rem)]">
          {/* 左：队列 */}
          <aside className="w-[200px] shrink-0 border-r border-black/5 bg-white dark:bg-gray-900 overflow-y-auto">
            <div className="px-3 py-2.5 text-[11px] font-semibold text-text-tertiary tracking-wide uppercase">队列</div>
            <div className="px-2 pb-3 space-y-1">
              {allProductions.map((prod) => (
                <button
                  key={prod.id}
                  type="button"
                  className={`w-full text-left px-2.5 py-2.5 rounded-lg transition-colors border border-transparent ${
                    selectedProdId === prod.id ? typeTheme.itemActive : 'hover:bg-gray-50 dark:hover:bg-white/5'
                  }`}
                  onClick={() => selectProduction(prod)}
                >
                  <div className="text-[13px] font-medium text-text-primary truncate leading-snug">
                    {prod.topic_keyword || prod.id}
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-[11px] text-text-tertiary">
                    <span className={`w-1.5 h-1.5 rounded-full ${statusDot(prod.status)}`} />
                    {statusLabel(prod.status)}
                    {prod.progress != null && <span className="ml-auto tabular-nums">{prod.progress}%</span>}
                  </div>
                </button>
              ))}
              {allProductions.length === 0 && (
                <div className="px-2 py-10 text-center">
                  <p className="text-xs text-text-tertiary mb-2">暂无{typeTheme.label}任务</p>
                  <button type="button" className="text-xs font-semibold text-brand" onClick={() => navigate('/topics')}>
                    去选题
                  </button>
                </div>
              )}
            </div>
          </aside>

          {/* 中：画布 */}
          <main className="flex-1 min-w-0 overflow-y-auto px-4 py-3">
            {/* SOP */}
            <div className="flex items-center gap-3 mb-3 min-h-[28px]">
              <span className="text-[11px] text-text-tertiary shrink-0">{handoverText}</span>
              <div className="flex-1 flex items-center gap-1 min-w-0">
                {currentSopSteps.map((step, i) => (
                  <div key={step.key} className="flex items-center gap-1.5 shrink-0">
                    <div className={`flex items-center gap-1.5 px-2 py-1 rounded-md text-[11px] font-medium shrink-0 ${sopStepClass(i)}`}>
                      <span className="opacity-70">{i + 1}</span>
                      {step.label}
                    </div>
                    {i < currentSopSteps.length - 1 && <div className="w-3 h-px bg-gray-200 dark:bg-gray-700 shrink-0" />}
                  </div>
                ))}
              </div>
            </div>

            {/* 视频画布 */}
            {activeContentType === 'video' && (
              <>
                <div className="rounded-xl overflow-hidden bg-[#0B0F1A] border border-black/10 shadow-sm mb-3">
                  <div className="aspect-video flex items-center justify-center relative">
                    <div className="absolute inset-0 opacity-25" style={{ background: 'radial-gradient(ellipse at 30% 20%, #7C3AED44, transparent 55%)' }} />
                    <div className="relative z-10 text-center text-white/85 px-4">
                      <p className="text-sm font-semibold">{displayPhaseLabel}</p>
                      <p className="text-xs text-white/45 mt-1">{displayTopic}</p>
                      <div className="w-40 mx-auto mt-3 h-1 bg-white/10 rounded-full overflow-hidden">
                        <div className="h-full rounded-full bg-violet-500 transition-all" style={{ width: `${displayProgress}%` }} />
                      </div>
                      <p className="text-[11px] text-white/40 mt-1.5 tabular-nums">{displayProgress}%</p>
                    </div>
                    <button
                      type="button"
                      className="absolute bottom-3 right-3 text-[11px] px-2.5 py-1.5 rounded-lg text-white/90 bg-white/10 hover:bg-white/20 border border-white/10"
                      onClick={previewAudio}
                    >
                      配音预览
                    </button>
                  </div>
                </div>
                <AudioDrivenTimeline
                  className="mb-3"
                  clips={audioTimelineClips}
                  totalDuration={audioTotalDuration}
                  rhythm="medium"
                  onSelectClip={onSelectClip}
                />
              </>
            )}

            {/* 图文画布 */}
            {activeContentType === 'image' && (
              <div className="rounded-xl border border-black/5 bg-white dark:bg-gray-900 p-4 mb-3">
                <div className="flex gap-4 items-start">
                  <div className="w-[132px] shrink-0">
                    <div className="rounded-[1.1rem] border-[2.5px] border-gray-800 dark:border-gray-200 bg-white overflow-hidden shadow-md">
                      <div className="h-4 bg-gray-800 dark:bg-gray-200" />
                      <div className={`aspect-[3/4] flex flex-col items-center justify-center relative px-2 ${imageCoverGradient}`}>
                        <p className="text-[11px] font-bold text-white text-center leading-tight drop-shadow">{displayTopic}</p>
                        <p className="text-[9px] text-white/75 mt-1">{imageStyle} · {imageRatio}</p>
                      </div>
                    </div>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-[11px] font-semibold text-text-secondary mb-2">素材 {imageReadyCount}/{imageSlots.length}</p>
                    <div className="grid grid-cols-2 gap-1.5 mb-3">
                      {imageSlots.map((img, i) => (
                        <button
                          key={img.page_id || i}
                          type="button"
                          className={`aspect-[4/3] rounded-lg flex flex-col items-center justify-center text-[11px] border transition-colors relative overflow-hidden ${
                            img.ready
                              ? 'border-gray-200 bg-gray-50 text-text-primary'
                              : img.status === 'generating'
                                ? 'border-rose-200 bg-rose-50/60 text-rose-600 animate-pulse'
                                : 'border-dashed border-gray-200 text-text-tertiary'
                          } ${selectedPageId === img.page_id ? 'ring-2 ring-rose-400 border-rose-300' : ''}`}
                          onClick={() => setSelectedPageId(img.page_id)}
                        >
                          <span>{img.label}</span>
                          {img.status === 'generating' && <span className="absolute bottom-1 text-[9px] text-rose-500">生成中</span>}
                          {img.ready && <span className="absolute bottom-1 text-[9px] text-emerald-600">就绪</span>}
                        </button>
                      ))}
                    </div>
                    <p className="text-[11px] font-semibold text-text-secondary mb-1">配文</p>
                    <p className="text-sm text-text-primary leading-relaxed">{imageCaption}</p>
                    <div className="flex flex-wrap gap-1 mt-2">
                      {imageTags.map((tag) => (
                        <span key={tag} className="text-[10px] px-1.5 py-0.5 rounded bg-gray-100 text-text-secondary">#{tag}</span>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* 文案画布 */}
            {activeContentType === 'text' && (
              <div className="rounded-xl border border-black/5 bg-white dark:bg-gray-900 overflow-hidden mb-3">
                <div className="flex items-center gap-2 px-3 py-2 border-b border-black/5 text-[11px] text-text-tertiary">
                  <span className="font-semibold text-text-secondary">文稿</span>
                  <span>{textTone}</span>
                  <span>·</span>
                  <span>{textPlatform}</span>
                  <span className="ml-auto tabular-nums">{textDraft.length} 字</span>
                </div>
                <div className="flex min-h-[360px]">
                  <textarea
                    value={textDraft}
                    onChange={(e) => setTextDraft(e.target.value)}
                    className="flex-1 p-4 text-sm leading-7 text-text-primary bg-transparent border-0 resize-none focus:outline-none"
                    placeholder="在这里写…"
                  />
                  <div className="w-[160px] shrink-0 border-l border-black/5 p-3 bg-gray-50/80 dark:bg-white/5">
                    <p className="text-[11px] font-semibold text-text-tertiary mb-2">大纲</p>
                    <ol className="space-y-2">
                      {textOutline.map((node, i) => (
                        <li key={i} className="text-[12px] text-text-primary leading-snug flex gap-2">
                          <span className="text-text-tertiary tabular-nums shrink-0">{i + 1}.</span>
                          <span>{node}</span>
                        </li>
                      ))}
                    </ol>
                    {textTitleVariants.length > 0 && (
                      <div className="mt-3">
                        <p className="text-[11px] font-semibold text-text-tertiary mb-1">标题变体</p>
                        {textTitleVariants.slice(0, 3).map((tv, i) => (
                          <p key={i} className="text-[11px] text-text-secondary leading-snug mb-1">· {tv}</p>
                        ))}
                      </div>
                    )}
                    {textCompliance && textCompliance.pass === false && (
                      <p className="mt-2 text-[10px] text-red-500">合规未通过</p>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* 底栏操作 */}
            <div className="flex items-center gap-2 sticky bottom-0 py-2 bg-[#F7F8FA]/95 dark:bg-gray-950/95 backdrop-blur">
              {selectedProd?.status === 'active' && (
                <button type="button" className="px-3 py-2 rounded-lg text-xs font-medium border border-black/10 bg-white hover:bg-gray-50" onClick={() => onPause(selectedProd)}>
                  暂停
                </button>
              )}
              {selectedProd && selectedProd.status !== 'completed' && (
                <button type="button" className="px-3 py-2 rounded-lg text-xs font-medium border border-red-200 text-red-500 hover:bg-red-50" onClick={() => onDiscard(selectedProd)}>
                  丢弃
                </button>
              )}
              <div className="flex-1" />
              <button
                type="button"
                className={`px-4 py-2 rounded-lg text-xs font-semibold text-white shadow-sm ${typeTheme.primaryBtn}`}
                onClick={() => confirmDraft(selectedProd || { id: 'demo_' + activeContentType, production_id: 'demo', status: 'queued' })}
              >
                {activeContentType === 'video' ? '确认视频' : activeContentType === 'image' ? '确认图文' : '确认文案'}
              </button>
            </div>
          </main>

          {/* 右：工具 */}
          <aside className="w-[300px] shrink-0 border-l border-black/5 bg-white dark:bg-gray-900 overflow-y-auto flex flex-col">
            <div className="px-3 py-2.5 text-[11px] font-semibold text-text-tertiary tracking-wide uppercase border-b border-black/5">
              {typeTheme.toolTitle}
            </div>
            <div className="p-3 flex-1 flex flex-col min-h-0">
              {/* 视频工具 */}
              {activeContentType === 'video' && (
                <>
                  <VideoGenStatus className="mb-3" />
                  <DirectorEdit
                    className="flex-1 min-h-[220px] mb-3"
                    editHistory={editHistory}
                    thinking={directorThinking}
                    onSend={onDirectorSend}
                    onUndo={onDirectorUndo}
                    onConfirmEdit={onConfirmEdit}
                    onRejectEdit={onRejectEdit}
                  />
                  <ModelMarket onVideoModelChange={onVideoModelChange} />
                </>
              )}

              {/* 图文工具 */}
              {activeContentType === 'image' && (
                <>
                  <div className="space-y-3 mb-3">
                    <div>
                      <p className="text-[11px] font-semibold text-text-secondary mb-1.5">比例</p>
                      <div className="flex gap-1">
                        {['1:1', '3:4', '9:16'].map((r) => (
                          <button
                            key={r}
                            type="button"
                            className={`flex-1 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                              imageRatio === r
                                ? 'bg-gray-900 text-white border-gray-900 dark:bg-white dark:text-gray-900'
                                : 'bg-white border-gray-200 text-text-secondary hover:border-gray-300'
                            }`}
                            onClick={() => setImageRatio(r)}
                          >
                            {r}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <p className="text-[11px] font-semibold text-text-secondary mb-1.5">风格</p>
                      <div className="grid grid-cols-2 gap-1">
                        {['清透', '胶片', '极简', '赛博'].map((s) => (
                          <button
                            key={s}
                            type="button"
                            className={`py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                              imageStyle === s
                                ? 'bg-gray-900 text-white border-gray-900 dark:bg-white dark:text-gray-900'
                                : 'bg-white border-gray-200 text-text-secondary hover:border-gray-300'
                            }`}
                            onClick={() => setImageStyle(s)}
                          >
                            {s}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div className="flex-1 flex flex-col min-h-[160px] rounded-xl border border-black/5 overflow-hidden">
                    <div className="flex-1 overflow-y-auto p-2.5 space-y-2 max-h-44">
                      {imageChat.map((msg, i) => (
                        <div
                          key={i}
                          className={`text-xs px-2.5 py-2 rounded-lg max-w-[95%] leading-relaxed ${
                            msg.role === 'user'
                              ? 'ml-auto bg-gray-900 text-white dark:bg-white dark:text-gray-900'
                              : 'mr-auto bg-gray-50 text-text-primary'
                          }`}
                        >
                          {msg.text}
                        </div>
                      ))}
                    </div>
                    <div className="p-2 border-t border-black/5 space-y-1.5">
                      <div className="flex flex-wrap gap-1">
                        {['重做本页', '配文更口语', '确认大纲'].map((q) => (
                          <button
                            key={q}
                            type="button"
                            className="text-[10px] px-2 py-1 rounded-md bg-gray-50 text-text-secondary hover:bg-gray-100"
                            onClick={() => sendImageCmd(q)}
                          >
                            {q}
                          </button>
                        ))}
                      </div>
                      <div className="flex gap-1">
                        <input
                          value={imageCmd}
                          onChange={(e) => setImageCmd(e.target.value)}
                          className="flex-1 px-2.5 py-2 rounded-lg border border-gray-200 text-xs focus:outline-none focus:border-gray-400"
                          placeholder="改封面 / 配文…"
                          onKeyUp={(e) => e.key === 'Enter' && sendImageCmd(imageCmd)}
                        />
                        <button
                          type="button"
                          className="px-3 py-2 rounded-lg bg-gray-900 text-white text-xs font-semibold dark:bg-white dark:text-gray-900"
                          onClick={() => sendImageCmd(imageCmd)}
                        >
                          发送
                        </button>
                      </div>
                    </div>
                  </div>
                </>
              )}

              {/* 文案工具 */}
              {activeContentType === 'text' && (
                <>
                  <div className="space-y-3 mb-3">
                    <div>
                      <p className="text-[11px] font-semibold text-text-secondary mb-1.5">语气</p>
                      <div className="grid grid-cols-2 gap-1">
                        {['干货', '口语', '故事', '犀利'].map((t) => (
                          <button
                            key={t}
                            type="button"
                            className={`py-1.5 rounded-lg text-xs font-medium border ${
                              textTone === t
                                ? 'bg-gray-900 text-white border-gray-900 dark:bg-white dark:text-gray-900'
                                : 'bg-white border-gray-200 text-text-secondary'
                            }`}
                            onClick={() => setTextTone(t)}
                          >
                            {t}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <p className="text-[11px] font-semibold text-text-secondary mb-1.5">平台</p>
                      <div className="flex gap-1">
                        {['小红书', '抖音', '公众号'].map((p) => (
                          <button
                            key={p}
                            type="button"
                            className={`flex-1 py-1.5 rounded-lg text-xs font-medium border ${
                              textPlatform === p
                                ? 'bg-gray-900 text-white border-gray-900 dark:bg-white dark:text-gray-900'
                                : 'bg-white border-gray-200 text-text-secondary'
                            }`}
                            onClick={() => setTextPlatform(p)}
                          >
                            {p}
                          </button>
                        ))}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="w-full py-2 rounded-lg bg-gray-900 text-white text-xs font-semibold dark:bg-white dark:text-gray-900"
                      onClick={polishText}
                    >
                      一键润色
                    </button>
                  </div>
                  <div className="flex-1 flex flex-col min-h-[160px] rounded-xl border border-black/5 overflow-hidden">
                    <div className="flex-1 overflow-y-auto p-2.5 space-y-2 max-h-44">
                      {textChat.map((msg, i) => (
                        <div
                          key={i}
                          className={`text-xs px-2.5 py-2 rounded-lg max-w-[95%] leading-relaxed ${
                            msg.role === 'user'
                              ? 'ml-auto bg-gray-900 text-white dark:bg-white dark:text-gray-900'
                              : 'mr-auto bg-gray-50 text-text-primary'
                          }`}
                        >
                          {msg.text}
                        </div>
                      ))}
                    </div>
                    <div className="p-2 border-t border-black/5 space-y-1.5">
                      <div className="flex flex-wrap gap-1">
                        {['开头更抓人', '压缩到 300 字', '刷新出口包'].map((q) => (
                          <button
                            key={q}
                            type="button"
                            className="text-[10px] px-2 py-1 rounded-md bg-gray-50 text-text-secondary hover:bg-gray-100"
                            onClick={() => sendTextCmd(q)}
                          >
                            {q}
                          </button>
                        ))}
                      </div>
                      <div className="flex gap-1">
                        <input
                          value={textCmd}
                          onChange={(e) => setTextCmd(e.target.value)}
                          className="flex-1 px-2.5 py-2 rounded-lg border border-gray-200 text-xs focus:outline-none focus:border-gray-400"
                          placeholder="改开头 / 结构…"
                          onKeyUp={(e) => e.key === 'Enter' && sendTextCmd(textCmd)}
                        />
                        <button
                          type="button"
                          className="px-3 py-2 rounded-lg bg-gray-900 text-white text-xs font-semibold dark:bg-white dark:text-gray-900"
                          onClick={() => sendTextCmd(textCmd)}
                        >
                          发送
                        </button>
                      </div>
                    </div>
                  </div>
                </>
              )}
            </div>
          </aside>
        </div>
      </div>
    </PageDecor>
  )
}
