import api from './client'

export const reviewsApi = {
  /** 获取周复盘报告（Screen 3） */
  getWeeklyReport(start, end) {
    return api.get('/reviews/weekly', { params: { start, end } })
  },

  /** 应用下周建议 */
  applySuggestions(data) {
    return api.post('/reviews/apply', data)
  },

  /** 获取生产溯源（V2 — Screen 3 最火选题底部） */
  getLineage(taskId) {
    return api.get(`/reviews/lineage/${taskId}`)
  },
}
