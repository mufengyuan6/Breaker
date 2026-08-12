import api from './client'

export const productionsApi = {
  /** 获取生产队列（Screen 2） */
  getProductions(params = {}) {
    return api.get('/productions/queue', { params })
  },

  /** 审核通过（Checkpoint B） */
  approveProduction(productionId, data = {}) {
    return api.post(`/productions/${productionId}/approve`, data)
  },

  /** 获取风格注册表 */
  getStyleRegistry() {
    return api.get('/productions/style-registry')
  },

  /** 确认初稿（v4 权力交接 Checkpoint C） */
  confirmDraft(data) {
    return api.post('/production/draft-confirm', data)
  },

  /** Director 对话式修改（复用 draft-confirm + edits） */
  directorEdit(productionId, command, userId = 'demo_user') {
    return api.post('/production/draft-confirm', {
      production_id: productionId,
      user_id: userId,
      confirmed: false,
      edits: [{ type: 'director_cmd', command }],
    })
  },

  /** v5.1：启动生产（content_type: video | image_text | text） */
  runProduction(data) {
    return api.post('/production/run', data)
  },

  /** v5.1：图文大纲 */
  getOutline(productionId) {
    return api.get(`/productions/${productionId}/outline`)
  },

  updateOutline(productionId, data) {
    return api.put(`/productions/${productionId}/outline`, data)
  },

  /** v5.1：单页重绘 */
  retakePage(productionId, pageId, data = {}) {
    return api.post(`/productions/${productionId}/pages/${pageId}/retake`, {
      keep_style: true,
      ...data,
    })
  },

  /** v5.1：配文 / 文案出口包 */
  getCopyPack(productionId) {
    return api.get(`/productions/${productionId}/copy-pack`)
  },
}
