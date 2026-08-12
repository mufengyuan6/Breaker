import { useState, useEffect, useMemo, useCallback } from 'react'
import PageDecor from '@/components/PageDecor'
import BreakerIcon from '@/components/BreakerIcon'
import { useToast } from '@/hooks/useToast'
import { useFavoritesStore } from '@/stores/favorites'
import api from '@/api/client'

const alphaOptions = [
  { value: 'cautious', label: '保守' },
  { value: 'balanced', label: '平衡' },
  { value: 'aggressive', label: '冒险' },
]

const penetrationTypes = [
  { type: 'theme', label: '主题渗透', desc: '根据偏好推荐新选题方向' },
  { type: 'style', label: '风格渗透', desc: '从收藏推断视觉风格偏好' },
  { type: 'platform', label: '平台渗透', desc: '根据数据推荐发布平台' },
]

const collectionCategories = ['全部', 'AI绘画', 'AI视频', '效率工具', 'AI开发', '排版参考', '其他']
const collectionTypes = [
  { value: 'reference_video', label: '参考视频' },
  { value: 'reference_image', label: '参考图文' },
  { value: 'copywriting_style', label: '文案风格' },
]

function favIcon(type) {
  const m = { reference_video: 'film', reference_image: 'image', copywriting_style: 'file' }
  return m[type] || 'pin'
}

export default function Screen5() {
  const toast = useToast()
  const favStore = useFavoritesStore()

  // ===== 画像 =====
  const [profile, setProfile] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [alphaPreset, setAlphaPreset] = useState('balanced')
  const [showAlphaPicker, setShowAlphaPicker] = useState(false)

  const stageLabel = useMemo(() => {
    const map = { 1: '探索期', 2: '转型期', 3: '稳定期' }
    return map[profile?.stage] || '探索期'
  }, [profile?.stage])

  const stageClass = useMemo(() => {
    const map = {
      1: 'bg-accent/10 text-accent',
      2: 'bg-warning/10 text-warning',
      3: 'bg-success/10 text-success',
    }
    return map[profile?.stage] || 'bg-gray-100 text-text-secondary'
  }, [profile?.stage])

  const alphaLabel = useMemo(() => {
    const map = { cautious: '保守', balanced: '平衡', aggressive: '冒险' }
    return map[alphaPreset] || '平衡'
  }, [alphaPreset])

  const alphaBadgeClass = useMemo(() => {
    const map = {
      cautious: 'bg-gray-100 dark:bg-gray-700 text-text-secondary',
      balanced: 'bg-brand/10 text-brand',
      aggressive: 'bg-accent/10 text-accent',
    }
    return map[alphaPreset] || ''
  }, [alphaPreset])

  // ===== 渗透 =====
  const [penetrationState, setPenetrationState] = useState({
    theme: 'recommend',
    style: 'recommend',
    platform: 'recommend',
  })

  // ===== 收藏 =====
  const [activeFavCategory, setActiveFavCategory] = useState('全部')
  const [showAddCollection, setShowAddCollection] = useState(false)
  const [newCollection, setNewCollection] = useState({ type: 'reference_video', url: '', note: '' })

  const filteredFavorites = useMemo(() => {
    const items = favStore.favorites || []
    if (activeFavCategory === '全部') return items
    return items.filter(i => i.category === activeFavCategory)
  }, [favStore.favorites, activeFavCategory])

  // ===== 多账号 =====
  const [accounts, setAccounts] = useState([
    { id: 'default', name: '默认档案', platform: '' },
    { id: 'douyin_tech', name: '抖音·科技号', platform: '抖音' },
  ])
  const [activeAccountId, setActiveAccountId] = useState('default')
  const [showAddAccount, setShowAddAccount] = useState(false)
  const [newAccountName, setNewAccountName] = useState('')

  const switchAccount = useCallback((id) => {
    setActiveAccountId(id)
    const acct = accounts.find(a => a.id === id)
    toast.success(`已切换至「${acct?.name}」`)
  }, [accounts, toast])

  const doAddAccount = useCallback(() => {
    const name = newAccountName.trim()
    if (!name) return
    const id = 'acct_' + Date.now()
    setAccounts(prev => [...prev, { id, name, platform: '' }])
    setActiveAccountId(id)
    setNewAccountName('')
    setShowAddAccount(false)
    toast.success(`「${name}」已创建`)
  }, [newAccountName, toast])

  // ===== 导入确认 =====
  const [showImport, setShowImport] = useState(false)
  const [importUrl, setImportUrl] = useState('')
  const [importAnalysis, setImportAnalysis] = useState(null)
  const [importCustomNote, setImportCustomNote] = useState('')

  const analyzeImport = useCallback(() => {
    setImportAnalysis({
      options: [
        { key: 'tone', label: '色调（暖橙调）', checked: false },
        { key: 'composition', label: '构图（中心对称）', checked: false },
        { key: 'title_style', label: '标题排版（大字+数字）', checked: false },
        { key: 'atmosphere', label: '整体氛围', checked: false },
      ],
    })
  }, [])

  const confirmImport = useCallback(() => {
    const checked = importAnalysis?.options.filter(o => o.checked).map(o => o.key) || []
    const custom = importCustomNote.trim()
    const item = {
      id: 'import_' + Date.now(),
      url: importUrl,
      type: 'reference_image',
      title: importUrl.slice(0, 40),
      category: checked.length > 0 ? checked[0] : '其他',
      params: checked.length > 0 ? { preferences: checked } : null,
      source: 'import',
      note: custom,
    }
    favStore.addFavorite({ ...item, topic_id: item.id })
    toast.success('素材已导入，偏好已记录')
    setShowImport(false)
    setImportUrl('')
    setImportAnalysis(null)
    setImportCustomNote('')
  }, [importAnalysis, importUrl, importCustomNote, favStore, toast])

  const applyFavoriteToProduction = useCallback((item) => {
    toast.success(`「${item.title || item.id}」的参考参数已应用`)
  }, [toast])

  // ===== API 方法 =====
  const loadProfile = useCallback(async () => {
    try {
      const res = await api.get('/profile', { params: { user_id: 'demo_user' } })
      setProfile(res)
      setAlphaPreset(res.alpha_preset || 'balanced')
    } catch { /* silent */ }
    finally { setIsLoading(false) }
  }, [])

  const setAlpha = useCallback(async (preset) => {
    try {
      await api.post('/profile/alpha', { user_id: 'demo_user', preset })
      setAlphaPreset(preset)
      const label = { cautious: '保守', balanced: '平衡', aggressive: '冒险' }[preset] || '平衡'
      toast.success(`记忆权重已切换为「${label}」`)
      setShowAlphaPicker(false)
    } catch {
      toast.error('设置失败')
    }
  }, [toast])

  const tryPenetration = useCallback(async (type) => {
    try {
      const res = await api.get(`/penetration/${type}`, { params: { user_id: 'demo_user' } })
      if (res.trigger_state !== 'none') {
        toast.success(res.content)
      }
    } catch { /* silent */ }
  }, [toast])

  const cyclePenetration = useCallback((type) => {
    setPenetrationState(prev => {
      const cycle = { recommend: 'suggest', suggest: 'recommend' }
      return { ...prev, [type]: cycle[prev[type]] }
    })
  }, [])

  const doAddCollection = useCallback(async () => {
    if (!newCollection.url) return
    try {
      const res = await api.post('/collections', {
        user_id: 'demo_user',
        account_id: 'default',
        collection_type: newCollection.type,
        content: {
          url: newCollection.url,
          note: newCollection.note,
          theme: 'AI绘画',
        },
      })
      if (res.requires_confirmation) {
        toast.success('链接已识别，解析特征后确认再入库')
      } else {
        toast.success('收藏已添加')
      }
      setShowAddCollection(false)
      setNewCollection({ type: 'reference_video', url: '', note: '' })
    } catch {
      toast.error('添加失败')
    }
  }, [newCollection, toast])

  const loadCollections = useCallback(async () => {
    try {
      const res = await api.get('/collections', { params: { user_id: 'demo_user', account_id: activeAccountId || 'default' } })
      const items = res?.collections || []
      if (items.length) {
        const mapped = items.map((c) => ({
          id: c.id || c.collection_id,
          type: c.type || 'reference_video',
          title: c.title || c.note || c.url,
          category: c.category || '其他',
          url: c.url || '',
          source: c.source || 'manual',
          params: c.params || null,
          note: c.note || '',
        }))
        const existing = new Set((favStore.favorites || []).map((i) => i.id))
        mapped.forEach((m) => {
          if (!existing.has(m.id)) favStore.addFavorite({ ...m, topic_id: m.id })
        })
      }
    } catch (e) {
      console.warn('load collections failed:', e?.message || e)
    }
  }, [activeAccountId, favStore])

  // ===== 生命周期 =====
  useEffect(() => {
    loadProfile()
    favStore.loadFromLocal()
    loadCollections()
  }, [loadProfile, loadCollections, favStore])

  return (
    <PageDecor className="screen-5" data-page="me">
      <div className="min-h-screen px-4 pt-12 pb-20 max-w-lg mx-auto lg:max-w-4xl lg:px-8">
        <div className="ui-title-bar">
          <h1 className="ui-title" style={{ background: 'linear-gradient(180deg, #D97706, #FBBF24)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>我的</h1>
        </div>

        {/* 多账号切换 */}
        <div className="ui-card p-4 mb-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-bold text-text-primary">账号档案</h2>
            <button className="text-xs font-semibold hover:underline" style={{ color: 'var(--page-accent)' }} onClick={() => setShowAddAccount(true)}>+ 新建</button>
          </div>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {accounts.map(acct => (
              <button key={acct.id} type="button"
                className={`ui-chip shrink-0 ${activeAccountId === acct.id ? 'is-active' : ''}`}
                onClick={() => switchAccount(acct.id)}
              >
                {acct.name}
                {acct.platform && <span className="text-[10px] opacity-70 ml-1">{acct.platform}</span>}
              </button>
            ))}
          </div>
        </div>

        {/* 新建账号弹窗 */}
        {showAddAccount && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center">
            <div className="bg-white dark:bg-gray-800 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-sm p-6 pb-10 shadow-xl">
              <h3 className="text-base font-bold text-text-primary mb-4">新建账号档案</h3>
              <input value={newAccountName} onChange={e => setNewAccountName(e.target.value)} placeholder="档案名称，如「抖音-科技号」"
                className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-4" />
              <div className="flex gap-2">
                <button className="flex-1 py-2.5 rounded-lg text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                  onClick={() => setShowAddAccount(false)}>取消</button>
                <button className="ui-btn-primary flex-1 py-2.5 text-sm disabled:opacity-30"
                  disabled={!newAccountName.trim()}
                  onClick={doAddAccount}>创建</button>
              </div>
            </div>
          </div>
        )}

        {/* ===== 画像概览区 ===== */}
        <div className="bg-surface rounded-2xl shadow-sm p-5 mb-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-text-primary">被动画像</h2>
            <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${stageClass}`}>{stageLabel}</span>
          </div>

          {/* 画像骨架 */}
          {isLoading && (
            <div className="space-y-3 animate-pulse">
              <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-2/3" />
              <div className="h-3 bg-gray-200 dark:bg-gray-700 rounded w-1/2" />
              <div className="h-3 bg-gray-200 dark:bg-gray-700 rounded w-3/4" />
            </div>
          )}

          {profile ? (
            <>
              {/* 主题偏好 */}
              <div className="mb-3">
                <div className="flex items-center gap-2 text-xs text-text-secondary mb-1.5">
                  <span className="w-2 h-2 rounded-full bg-accent" />
                  主题偏好
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(profile.preference_vector?.theme_scores || {}).map(([theme, score]) => (
                    <span key={theme}
                      className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                        score > 80 ? 'bg-brand/10 text-brand' : score > 60 ? 'bg-gray-100 dark:bg-gray-700 text-text-secondary' : 'bg-gray-50 dark:bg-gray-800 text-text-tertiary'
                      }`}
                    >{theme} {score}%</span>
                  ))}
                </div>
              </div>

              {/* 风格偏好 */}
              <div className="mb-3">
                <div className="flex items-center gap-2 text-xs text-text-secondary mb-1.5">
                  <span className="w-2 h-2 rounded-full bg-success" />
                  风格偏好
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {Object.keys(profile.preference_vector?.color_weights || {}).length > 0 && (
                    <div className="bg-gray-50 dark:bg-gray-700 rounded-xl px-3 py-1.5">
                      <span className="text-[10px] text-text-tertiary">色彩</span>
                      <div className="text-xs text-text-primary font-medium mt-0.5">
                        {Object.entries(profile.preference_vector.color_weights).map(([c, w]) => (
                          <span key={c} className="mr-2">{c} {(w * 100).toFixed(0)}%</span>
                        ))}
                      </div>
                    </div>
                  )}
                  {Object.keys(profile.preference_vector?.copy_weights || {}).length > 0 && (
                    <div className="bg-gray-50 dark:bg-gray-700 rounded-xl px-3 py-1.5">
                      <span className="text-[10px] text-text-tertiary">文案</span>
                      <div className="text-xs text-text-primary font-medium mt-0.5">
                        {Object.entries(profile.preference_vector.copy_weights).map(([c, w]) => (
                          <span key={c} className="mr-2">{c} {(w * 100).toFixed(0)}%</span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* 主题上下文 */}
              <div>
                <div className="flex items-center gap-2 text-xs text-text-secondary mb-1.5">
                  <span className="w-2 h-2 rounded-full bg-brand" />
                  创作方向
                </div>
                <div className="flex gap-3 text-xs">
                  <span className="text-text-primary font-medium">主赛道: {profile.theme_context?.primary || '—'}</span>
                  <span className="text-text-secondary">副赛道: {profile.theme_context?.secondary || '—'}</span>
                  <span className="text-text-tertiary">探索: {profile.theme_context?.exploring || '—'}</span>
                </div>
              </div>
            </>
          ) : (
            !isLoading && <div className="text-xs text-text-tertiary text-center py-4">暂无画像数据</div>
          )}

          {/* 记忆权重档位 */}
          <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800 flex items-center justify-between">
            <div>
              <span className="text-xs text-text-secondary">记忆权重</span>
              <span className={`ml-1.5 text-[10px] px-1.5 py-0.5 rounded-full ${alphaBadgeClass}`}>{alphaLabel}</span>
            </div>
            <button className="text-xs text-brand font-medium hover:underline" onClick={() => setShowAlphaPicker(!showAlphaPicker)}>调整</button>
          </div>
          {/* 权重选择 */}
          {showAlphaPicker && (
            <div className="mt-2 flex gap-2">
              {alphaOptions.map(a => (
                <button key={a.value}
                  className={`flex-1 py-1.5 rounded-xl text-[10px] font-medium border transition-colors ${
                    alphaPreset === a.value ? 'border-brand bg-brand/10 text-brand' : 'border-gray-200 dark:border-gray-600 text-text-secondary'
                  }`}
                  onClick={() => setAlpha(a.value)}
                >{a.label}</button>
              ))}
            </div>
          )}
        </div>

        {/* ===== 渗透提示设置 ===== */}
        <div className="bg-surface rounded-2xl shadow-sm p-5 mb-4">
          <h2 className="text-sm font-semibold text-text-primary mb-3">情境触发</h2>
          <div className="space-y-2">
            {penetrationTypes.map(p => (
              <div key={p.type} className="flex items-center justify-between py-2">
                <div>
                  <span className="text-sm text-text-primary">{p.label}</span>
                  <p className="text-[10px] text-text-tertiary">{p.desc}</p>
                </div>
                <div className="flex gap-1">
                  <button className={`text-xs px-2 py-1 rounded-lg transition-colors ${
                    penetrationState[p.type] === 'recommend' ? 'bg-success/10 text-success font-medium' : 'bg-gray-100 dark:bg-gray-700 text-text-tertiary'
                  }`} onClick={() => tryPenetration(p.type)}>推荐</button>
                  <button className={`text-xs px-2 py-1 rounded-lg transition-colors ${
                    penetrationState[p.type] === 'suggest' ? 'bg-warning/10 text-warning font-medium' : 'bg-gray-100 dark:bg-gray-700 text-text-tertiary'
                  }`} onClick={() => cyclePenetration(p.type)}>建议</button>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* ===== 收藏偏好库 ===== */}
        <div className="bg-surface rounded-2xl shadow-sm p-5 mb-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-text-primary">收藏偏好库</h2>
            <span className="text-[10px] text-text-tertiary">{favStore.favCount} 项</span>
          </div>

          {/* 收藏分类筛选 */}
          <div className="flex gap-1.5 mb-3 overflow-x-auto pb-1">
            {collectionCategories.map(c => (
              <button key={c}
                className={`text-[10px] px-2 py-1 rounded-full whitespace-nowrap transition-colors ${
                  activeFavCategory === c ? 'bg-brand text-white' : 'bg-gray-100 dark:bg-gray-700 text-text-secondary hover:text-text-primary'
                }`}
                onClick={() => setActiveFavCategory(c)}
              >{c}</button>
            ))}
          </div>

          {/* 收藏列表 */}
          {filteredFavorites.length === 0 ? (
            <div className="text-center py-6">
              <p className="text-xs text-text-tertiary">暂无收藏</p>
              <p className="text-[10px] text-text-tertiary mt-1">在选题页收藏，或从外部导入参考素材</p>
            </div>
          ) : (
            <div className="space-y-1 max-h-64 overflow-y-auto">
              {filteredFavorites.map(item => (
                <div key={item.id} className="flex items-center gap-2 py-2 px-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-750 transition-colors">
                  <BreakerIcon name={favIcon(item.type)} size="md" className="shrink-0 text-text-secondary" />
                  <div className="flex-1 min-w-0">
                    <div className="text-xs text-text-primary line-clamp-1">{item.title || item.keyword || item.url}</div>
                    <div className="flex gap-1 mt-0.5">
                      <span className="text-[10px] text-text-tertiary">{item.category || '未分类'}</span>
                      {item.params && <span className="text-[10px] text-brand inline-flex items-center gap-0.5"><BreakerIcon name="ruler" size="xs" /> 含参数</span>}
                      {item.source === 'import' && <span className="text-[10px] text-accent inline-flex items-center gap-0.5"><BreakerIcon name="download" size="xs" /> 导入</span>}
                    </div>
                  </div>
                  <button className="text-xs text-brand shrink-0 hover:underline" onClick={() => applyFavoriteToProduction(item)}>应用</button>
                </div>
              ))}
            </div>
          )}

          {/* 操作按钮组 */}
          <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800 flex gap-2">
            <button className="flex-1 py-2 rounded-xl border border-dashed border-gray-300 dark:border-gray-600 text-xs text-text-secondary hover:text-brand hover:border-brand transition-colors"
              onClick={() => setShowAddCollection(true)}>+ 添加收藏</button>
            <button className="flex-1 py-2 rounded-xl border border-dashed border-gray-300 dark:border-gray-600 text-xs text-text-secondary hover:text-accent hover:border-accent transition-colors"
              onClick={() => setShowImport(true)}><BreakerIcon name="download" size="sm" /> 外部导入</button>
          </div>
        </div>

        {/* 外部导入 + 交互确认浮层 */}
        {showImport && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center">
            <div className="bg-white dark:bg-gray-800 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-sm p-6 pb-10 shadow-xl max-h-[85vh] overflow-y-auto">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-base font-bold text-text-primary flex items-center gap-2"><BreakerIcon name="download" size="md" /> 外部导入</h3>
                <button className="text-text-tertiary hover:text-text-secondary text-lg leading-none" onClick={() => setShowImport(false)}>&times;</button>
              </div>
              {/* 输入链接/描述 */}
              <input value={importUrl} onChange={e => setImportUrl(e.target.value)} placeholder="粘贴链接或描述参考素材..."
                className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-3" />
              <button className="w-full py-2 rounded-xl bg-brand/10 text-brand text-sm mb-4 hover:bg-brand/20 transition-colors disabled:opacity-30"
                disabled={!importUrl.trim()}
                onClick={analyzeImport}><BreakerIcon name="search" size="sm" /> 分析素材</button>

              {/* 交互确认：你喜欢这个的什么？ */}
              {importAnalysis && (
                <div className="border border-gray-200 dark:border-gray-700 rounded-xl p-3 mb-3">
                  <p className="text-xs font-medium text-text-primary mb-2">你喜欢这个的什么？</p>
                  <div className="space-y-1.5">
                    {importAnalysis.options.map(opt => (
                      <label key={opt.key} className="flex items-center gap-2 text-xs text-text-secondary cursor-pointer py-1">
                        <input type="checkbox" checked={opt.checked} className="rounded accent-brand"
                          onChange={e => {
                            const checked = e.target.checked
                            setImportAnalysis(prev => ({
                              ...prev,
                              options: prev.options.map(o => o.key === opt.key ? { ...o, checked } : o),
                            }))
                          }} />
                        {opt.label}
                      </label>
                    ))}
                    <div className="flex items-center gap-2 pt-1">
                      <span className="text-xs text-text-tertiary">其他:</span>
                      <input value={importCustomNote} onChange={e => setImportCustomNote(e.target.value)} placeholder="补充说明..."
                        className="flex-1 px-2 py-1 text-xs rounded border border-gray-200 dark:border-gray-600 bg-transparent text-text-primary" />
                    </div>
                  </div>
                </div>
              )}

              {/* 确认导入 */}
              <div className="flex gap-2">
                <button className="flex-1 py-2.5 rounded-lg text-sm text-text-secondary hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                  onClick={() => { setShowImport(false); setImportAnalysis(null) }}>取消</button>
                {importAnalysis && (
                  <button className="flex-1 py-2.5 rounded-lg text-sm bg-accent text-white hover:bg-accent-hover transition-colors"
                    onClick={confirmImport}>确认导入</button>
                )}
              </div>
            </div>
          </div>
        )}

        {/* 添加收藏浮层 */}
        {showAddCollection && (
          <div className="fixed inset-0 z-40 bg-black/30 flex items-end sm:items-center justify-center">
            <div className="bg-white dark:bg-gray-800 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-sm p-6 pb-10 shadow-xl">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-base font-bold text-text-primary">添加收藏</h3>
                <button className="text-text-tertiary hover:text-text-secondary text-lg leading-none" onClick={() => setShowAddCollection(false)}>&times;</button>
              </div>
              {/* 类型选择 */}
              <div className="flex gap-2 mb-4">
                {collectionTypes.map(t => (
                  <button key={t.value}
                    className={`flex-1 py-2 rounded-xl text-xs font-medium border transition-colors ${
                      newCollection.type === t.value ? 'border-brand bg-brand/10 text-brand' : 'border-gray-200 dark:border-gray-600 text-text-secondary'
                    }`}
                    onClick={() => setNewCollection(prev => ({ ...prev, type: t.value }))}
                  >{t.label}</button>
                ))}
              </div>
              {/* 链接输入 */}
              <input value={newCollection.url} onChange={e => setNewCollection(prev => ({ ...prev, url: e.target.value }))}
                placeholder="粘贴参考链接（小红书/抖音/YouTube...）"
                className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-3" />
              {/* 备注 */}
              <textarea value={newCollection.note} onChange={e => setNewCollection(prev => ({ ...prev, note: e.target.value }))}
                placeholder="备注标签、喜欢的原因..."
                rows={2}
                className="w-full px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-text-primary mb-3 resize-none" />
              <button className="w-full py-3 rounded-xl bg-brand text-white text-sm font-semibold hover:brightness-110 transition-colors disabled:opacity-50"
                disabled={!newCollection.url}
                onClick={doAddCollection}>确认添加</button>
            </div>
          </div>
        )}
      </div>
    </PageDecor>
  )
}
