import { create } from 'zustand'
import { topicsApi } from '@/api/topics'

// Mock 选题数据（含指标）— 后端接通后替换为 API
function mockTopics() {
  return [
    {
      topic_id: 't1', keyword: '即梦AI新品上手实测', category: 'ai_tool', format: 'video',
      score: 96, confidence: 0.92, trend: 'rising',
      description: '深度体验即梦最新功能，对比竞品差异',
      tags: ['AI工具', '产品评测', '短视频'],
      source: '抖音热搜',
      metrics: { likes: 23400, comments: 1890, shares: 5600, total: 30890 },
    },
    {
      topic_id: 't2', keyword: '10个AI工具效率对比', category: 'comparison', format: 'image',
      score: 89, confidence: 0.87, trend: 'rising',
      description: '2026年最新AI工具横向评测，帮你选对工具',
      tags: ['效率工具', '对比评测', '图文'],
      source: '小红书',
      metrics: { likes: 18700, comments: 3200, shares: 8900, total: 30800 },
    },
    {
      topic_id: 't3', keyword: 'AI程序员24小时Vlog', category: 'lifestyle', format: 'video',
      score: 91, confidence: 0.85, trend: 'stable',
      description: '真实记录AI程序员的一天，展示工作流',
      tags: ['程序员', 'Vlog', '日常'],
      source: 'B站热门',
      metrics: { likes: 45200, comments: 5600, shares: 3400, total: 54200 },
    },
    {
      topic_id: 't4', keyword: 'Cursor vs Copilot 实战对比', category: 'comparison', format: 'video',
      score: 84, confidence: 0.83, trend: 'rising',
      description: '两款AI编程助手深度实测，开发效率提升多少？',
      tags: ['编程工具', '对比', '效率'],
      source: 'GitHub Trending',
      metrics: { likes: 31200, comments: 4500, shares: 7200, total: 42900 },
    },
    {
      topic_id: 't5', keyword: 'AI绘画提示词进阶指南', category: 'tutorial', format: 'image',
      score: 77, confidence: 0.78, trend: 'falling',
      description: '从入门到精通，Midjourney/DALL-E提示词技巧大全',
      tags: ['AI绘画', '教程', '提示词'],
      source: '小红书',
      metrics: { likes: 12100, comments: 980, shares: 4200, total: 17280 },
    },
    {
      topic_id: 't6', keyword: '大模型价格战深度分析', category: 'insight', format: 'text',
      score: 82, confidence: 0.81, trend: 'rising',
      description: '国内大模型厂商激烈竞争，对创业者和用户意味着什么',
      tags: ['行业分析', '大模型', '深度'],
      source: '36氪',
      metrics: { likes: 8900, comments: 2100, shares: 3400, total: 14400 },
    },
    {
      topic_id: 't7', keyword: '用AI做副业月入过万', category: 'tutorial', format: 'video',
      score: 73, confidence: 0.71, trend: 'rising',
      description: '真实案例：如何用AI工具开启副业变现之路',
      tags: ['副业', 'AI变现', '案例'],
      source: '抖音热搜',
      metrics: { likes: 67300, comments: 8900, shares: 15600, total: 91800 },
    },
  ]
}

export const useStrategyReportStore = create((set, get) => ({
  topics: [],
  selectedTopics: [],
  strategyReport: null,
  isLoading: false,
  lastUpdated: null,

  // ===== Computed =====
  get topTopics() {
    return [...get().topics]
      .sort((a, b) => (b.score || 0) - (a.score || 0))
      .slice(0, 3)
  },
  get hasTopics() {
    return get().topics.length > 0
  },

  async fetchTopics() {
    set({ isLoading: true })
    try {
      // 先尝试 API
      const data = await topicsApi.getTopics()
      if (data && data.topics && data.topics.length > 0) {
        set({ topics: data.topics })
      } else {
        // 回退到 mock 数据
        set({ topics: mockTopics() })
      }
      // 生成策略报告摘要
      set({
        strategyReport: generateReport(get().topics),
        lastUpdated: new Date().toISOString(),
      })
    } catch (e) {
      // API 失败时用 mock
      set({
        topics: mockTopics(),
        strategyReport: generateReport(get().topics),
        lastUpdated: new Date().toISOString(),
      })
    } finally {
      set({ isLoading: false })
    }
  },

  selectTopic(topicId) {
    set((s) => {
      const topic = s.topics.find((t) => t.topic_id === topicId)
      if (topic && !s.selectedTopics.find((t) => t.topic_id === topicId)) {
        return { selectedTopics: [...s.selectedTopics, topic] }
      }
      return s
    })
  },

  deselectTopic(topicId) {
    set((s) => ({
      selectedTopics: s.selectedTopics.filter((t) => t.topic_id !== topicId),
    }))
  },

  addManualTopic(keyword) {
    if (!keyword.trim()) return null
    const topic = {
      topic_id: `manual_${Date.now()}`,
      keyword: keyword.trim(),
      category: 'manual',
      format: 'video',
      _format: 'video',
      _style: 'dynamic',
      score: 50,
      confidence: 0.5,
      trend: 'stable',
      tags: ['手动添加'],
      source: '用户',
      metrics: { likes: 0, comments: 0, shares: 0, total: 0 },
    }
    set((s) => ({ topics: [topic, ...s.topics] }))
    return topic
  },

  setStrategyReport(report) {
    set({ strategyReport: report })
  },

  $reset() {
    set({
      topics: [],
      selectedTopics: [],
      strategyReport: null,
      isLoading: false,
      lastUpdated: null,
    })
  },
}))

function generateReport(allTopics) {
  const rising = allTopics.filter((t) => t.trend === 'rising')
  const top3 = [...allTopics].sort((a, b) => (b.score || 0) - (a.score || 0)).slice(0, 3)
  return {
    summary: `本周热点 #AI工具 #效率对比 持续活跃，建议优先追`,
    riskWarning: rising.length < 2 ? '热点分散，建议拓宽选题范围' : null,
    candidates: top3.map((t) => ({
      id: t.topic_id,
      title: `${t.keyword}（${t.format === 'video' ? '视频' : t.format === 'image' ? '图文' : '文字'} · ${t.score}分）`,
      score: t.score,
    })),
    hotKeywords: ['AI工具', '效率', '编程', '副业'],
    totalCandidates: allTopics.length,
  }
}
