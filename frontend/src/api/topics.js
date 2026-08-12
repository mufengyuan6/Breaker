import api from './client'

export const topicsApi = {
  /** 获取今日选题策略（Screen 1） */
  getTopics(params = {}) {
    return api.get('/topics/strategy', { params })
  },

  /** 采纳选题 → 进入生产队列（Checkpoint A） */
  selectTopic(data) {
    return api.post('/topics/select', data)
  },

  /** 获取数据源状态（V2 新增 — Screen 1 顶部指示器） */
  getDataSources() {
    return api.get('/topics/data-sources')
  },
}
