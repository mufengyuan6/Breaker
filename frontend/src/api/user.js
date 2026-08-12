import api from './client'

export const userApi = {
  /** 获取身份配置（Screen 0 回显） */
  getIdentity(userId) {
    return api.get('/user/identity', { params: { user_id: userId } })
  },

  /** 提交刷一刷兴趣数据 → AI 推断身份（Screen 0） */
  submitInterest(data) {
    return api.post('/user/interest', data)
  },

  /** 保存用户画像配置 */
  saveProfile(data) {
    return api.post('/user/interest', data)
  },

  /** 加载用户画像 */
  loadProfile(userId) {
    return api.get('/user/identity', { params: { user_id: userId } })
  },
}
