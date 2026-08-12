import { create } from 'zustand'
import { userApi } from '@/api/user'

export const useUserProfileStore = create((set, get) => ({
  // ===== State =====
  // v4 扩展: diagnosis → ballTags → dataTable → swipe → identity → binding → done
  onboardingPhase: 'diagnosis', // diagnosis|ballTags|dataTable|swipe|identity|binding|done
  diagnosisAnswers: {},           // Q1/Q2/Q3 answers
  userStage: null,                // 推断的用户阶段: 1|2|3
  selectedBallTags: [],           // 球状标签多选
  tableRankings: [],              // 数据表格内容
  preferences: [],                // { cardId, category, action: 'like'|'dislike'|'skip', ts }
  interests: [],                  // 兴趣标签
  inferredNiche: '',              // AI 推断赛道
  inferredStyle: '',              // AI 推断风格
  inferredGoal: '',               // AI 推断目标
  niche: '',                      // 用户确认的赛道
  style: '',                      // 用户确认的风格
  goal: '',                       // 用户确认的目标
  platforms: [],                  // 目标平台
  aigcTools: false,               // 是否有AIGC工具
  onboardingDone: false,

  // ===== Computed =====
  get swipeCount() {
    return get().preferences.length
  },
  get hasEnoughData() {
    return get().swipeCount >= 6
  },
  get likeCount() {
    return get().preferences.filter((p) => p.action === 'like').length
  },
  get topInterests() {
    const counts = {}
    get().preferences
      .filter((p) => p.action === 'like')
      .forEach((p) => {
        if (p.category) counts[p.category] = (counts[p.category] || 0) + 1
      })
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([c]) => c)
  },
  get identity() {
    const s = get()
    return {
      niche: s.niche || s.inferredNiche,
      style: s.style || s.inferredStyle,
      goal: s.goal || s.inferredGoal,
    }
  },
  get stageLabel() {
    const m = { 1: '数据复盘+选题辅助', 2: '视频生产为主', 3: '从选题开始全程帮' }
    return get().userStage ? m[get().userStage] : ''
  },

  // ===== Actions: Diagnosis =====
  answerQ1(answer) {
    // 'has_experience' | 'no_experience'
    if (answer === 'has_experience') {
      // 继续 Q2
      set({ userStage: null, diagnosisAnswers: { ...get().diagnosisAnswers, q1: answer } })
    } else {
      // 直接 Q3: 无经验 → 兴趣定位
      set({
        userStage: 3,
        diagnosisAnswers: { ...get().diagnosisAnswers, q1: answer, q2: null },
      })
    }
  },

  answerQ2(answer) {
    // 'has_account' | 'new_account'
    const userStage = answer === 'has_account' ? 1 : 2
    // 有经验者跳过兴趣标签，直接去刷卡
    set({
      userStage,
      diagnosisAnswers: { ...get().diagnosisAnswers, q2: answer },
      onboardingPhase: 'swipe',
    })
  },

  answerQ3(tags) {
    // 无经验者回答: 喜欢什么/爱看什么/想做什么
    set({ selectedBallTags: tags, onboardingPhase: 'dataTable' })
  },

  gotoBallTags() {
    // 无经验者进入球状标签
    set({ onboardingPhase: 'ballTags' })
  },

  confirmTable() {
    set({ onboardingPhase: 'swipe' })
  },

  // ===== Actions: Swipe =====
  recordPreference(card, action) {
    set((s) => {
      const preferences = [
        ...s.preferences,
        { cardId: card.id, category: card.category, action, ts: Date.now() },
      ]
      const interests = [...s.interests]
      if (action === 'like' && card.category && !interests.includes(card.category)) {
        interests.push(card.category)
      }
      return { preferences, interests }
    })
  },

  finishSwiping() {
    get().inferIdentity()
  },

  // ===== Actions: Identity =====
  async inferIdentity() {
    const s = get()
    // API 优先
    try {
      const userId = 'user_' + Date.now()
      const payload = {
        user_id: userId,
        interests: [...s.interests, ...s.selectedBallTags.map((t) => t.id)],
        swipe_likes: s.preferences.filter((p) => p.action === 'like').map((p) => p.cardId),
        swipe_dislikes: s.preferences.filter((p) => p.action === 'dislike').map((p) => p.cardId),
        stage: s.userStage,
        ball_tags: s.selectedBallTags.map((t) => t.label),
      }
      const result = await userApi.submitInterest(payload)
      if (result && result.identity) {
        set({
          inferredNiche: result.identity.niche || '',
          inferredStyle: result.identity.style || '',
          inferredGoal: result.identity.goal || '',
        })
      }
    } catch (e) {
      console.warn('API identity inference failed, using local fallback:', e.message)
    }

    // local fallback
    const cur = get()
    if (!cur.inferredNiche) {
      const likes = cur.preferences.filter((p) => p.action === 'like')
      const categories = likes.map((p) => p.category)
      const catMap = {}
      categories.forEach((c) => { catMap[c] = (catMap[c] || 0) + 1 })
      const sorted = Object.entries(catMap).sort((a, b) => b[1] - a[1])
      let inferredNiche = ''
      if (sorted.length > 0) {
        inferredNiche = sorted[0][0]
        if (sorted.length > 1) inferredNiche += '\u3001' + sorted[1][0]
      } else {
        inferredNiche = '\u79d1\u6280\u6570\u7801'
      }
      set({ inferredNiche })
    }

    if (!get().inferredStyle) {
      const styleMap = {
        ai_tool: '\u4e13\u4e1a\u4e25\u8c28 + \u6570\u636e\u9a71\u52a8',
        hot_topic: '\u70ed\u70b9\u8ffd\u8e2a + \u5feb\u8282\u594f',
        data_story: '\u6570\u636e\u53ef\u89c6\u5316 + \u903b\u8f91\u6d41',
        comparison: '\u5bf9\u6bd4\u5206\u6790 + \u51b3\u7b56\u5bfc\u5411',
        tutorial: '\u6b65\u9aa4\u5316 + \u5b9e\u64cd\u6f14\u793a',
        lifestyle: '\u8f7b\u677e\u65e5\u5e38 + \u771f\u5b9e\u611f',
        entertainment: '\u8da3\u5473\u5316 + \u9ad8\u80fd\u91cf',
        insight: '\u6df1\u5ea6\u5206\u6790 + \u884c\u4e1a\u89c6\u89d2',
      }
      const topCat = get().preferences.filter((p) => p.action === 'like')[0]?.category
      set({ inferredStyle: styleMap[topCat] || '\u4e13\u4e1a\u4e25\u8c28' })
    }

    if (!get().inferredGoal) {
      let inferredGoal
      if (get().likeCount >= 8) inferredGoal = '\u5feb\u901f\u589e\u957f\u7c89\u4e1d\uff08\u6fc0\u8fdb\u578b\uff09'
      else if (get().likeCount >= 4) inferredGoal = '\u7a33\u5b9a\u5efa\u7acb\u5f71\u54cd\u529b\uff08\u7a33\u5065\u578b\uff09'
      else inferredGoal = '\u63a2\u7d22\u65b9\u5411\u627e\u611f\u89c9\uff08\u8bd5\u63a2\u578b\uff09'
      set({ inferredGoal })
    }

    set({ onboardingPhase: 'identity' })
  },

  confirmIdentity() {
    set({
      niche: get().inferredNiche,
      style: get().inferredStyle,
      goal: get().inferredGoal,
      onboardingPhase: 'binding',
    })
  },

  adjustIdentity(updates) {
    set((s) => ({
      niche: updates.niche !== undefined ? updates.niche : s.niche,
      style: updates.style !== undefined ? updates.style : s.style,
      goal: updates.goal !== undefined ? updates.goal : s.goal,
      onboardingPhase: 'binding',
    }))
  },

  // ===== Actions: Binding =====
  skipBinding() {
    get().completeOnboarding()
  },

  completeOnboarding() {
    set((s) => ({
      niche: s.niche || s.inferredNiche,
      style: s.style || s.inferredStyle,
      goal: s.goal || s.inferredGoal,
      onboardingPhase: 'done',
      onboardingDone: true,
    }))
    get().saveToLocal()
  },

  skipOnboarding() {
    set((s) => ({
      onboardingPhase: 'done',
      onboardingDone: true,
      niche: s.niche || '\u79d1\u6280\u6570\u7801',
      style: s.style || '\u4e13\u4e1a\u4e25\u8c28',
      goal: s.goal || '\u63a2\u7d22\u65b9\u5411',
    }))
    get().saveToLocal()
  },

  // ===== Persistence =====
  loadFromLocal() {
    try {
      const raw = localStorage.getItem('breaker_user_profile')
      if (raw) {
        const data = JSON.parse(raw)
        let onboardingPhase = 'diagnosis'
        if (data.onboardingDone) onboardingPhase = 'done'
        else if (data.userStage) onboardingPhase = 'swipe'
        set({
          onboardingDone: data.onboardingDone || false,
          niche: data.niche || '',
          style: data.style || '',
          goal: data.goal || '',
          interests: data.interests || [],
          platforms: data.platforms || [],
          aigcTools: data.aigcTools || false,
          preferences: data.preferences || [],
          diagnosisAnswers: data.diagnosisAnswers || {},
          userStage: data.userStage || null,
          selectedBallTags: data.selectedBallTags || [],
          onboardingPhase,
        })
      }
    } catch (e) {
      console.error('Failed to load profile:', e)
    }
  },

  saveToLocal() {
    try {
      const s = get()
      localStorage.setItem('breaker_user_profile', JSON.stringify({
        onboardingDone: s.onboardingDone,
        niche: s.niche,
        style: s.style,
        goal: s.goal,
        interests: s.interests,
        platforms: s.platforms,
        aigcTools: s.aigcTools,
        preferences: s.preferences,
        diagnosisAnswers: s.diagnosisAnswers,
        userStage: s.userStage,
        selectedBallTags: s.selectedBallTags,
      }))
    } catch (e) {
      console.error('Failed to save profile:', e)
    }
  },

  async saveProfile() {
    get().saveToLocal()
    try {
      const s = get()
      await userApi.saveProfile({
        interests: s.interests,
        niche: s.niche,
        style: s.style,
        goal: s.goal,
        platforms: s.platforms,
        aigc_tools: s.aigcTools,
      })
    } catch (e) {
      console.error('Failed to save profile:', e)
    }
  },

  async loadProfile() {
    get().loadFromLocal()
    try {
      const data = await userApi.getProfile()
      if (data) {
        set((s) => ({
          interests: data.interests || s.interests,
          niche: data.niche || s.niche,
          platforms: data.platforms || s.platforms,
          aigcTools: data.aigc_tools || s.aigcTools,
        }))
      }
    } catch (e) {
      console.error('Failed to load profile:', e)
    }
  },

  $reset() {
    set({
      onboardingPhase: 'diagnosis',
      diagnosisAnswers: {},
      userStage: null,
      selectedBallTags: [],
      preferences: [],
      interests: [],
      inferredNiche: '',
      inferredStyle: '',
      inferredGoal: '',
      niche: '',
      style: '',
      goal: '',
      platforms: [],
      aigcTools: false,
      onboardingDone: false,
    })
    localStorage.removeItem('breaker_user_profile')
  },
}))
