import axios from 'axios'

// 创建 axios 实例，统一配置基础 URL 和超时时间
const apiClient = axios.create({
  baseURL: '/api',
  timeout: 60000, // AI 处理可能耗时较长，设置 60s 超时
  headers: {
    'Content-Type': 'application/json',
  },
})

// 响应拦截器：统一处理错误，提取 data 字段
apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    // 将错误信息统一化后向上抛出，由业务层捕获并展示
    const message =
      error.response?.data?.detail ||
      error.response?.data?.message ||
      error.message ||
      '请求失败，请稍后重试'
    return Promise.reject(new Error(message))
  }
)

/**
 * 启动检索工作流
 * @param {string} abstract - 用户输入的摘要文本
 * @param {string[]} targetJournals - 用户限定的目标期刊（可选）
 * @returns {Promise<{ thread_id: string, keywords: string[], papers: object[] }>}
 */
export const startWorkflow = (abstract, targetJournals = []) => {
  return apiClient.post(
    '/workflow/start',
    {
      abstract,
      target_journals: targetJournals,
    },
    {
      // 启动检索可能耗时较长（OpenAlex 检索 + 向量计算），单独放宽超时
      timeout: 180000,
    }
  )
}

/**
 * 提交用户反馈（重新检索 或 继续打分）
 * @param {object} payload
 * @param {string} payload.thread_id - 当前会话的线程 ID
 * @param {'research'|'continue'} payload.action - 操作类型
 * @param {string[]} payload.keywords - 当前的关键词列表（重新检索时使用）
 * @param {string[]} payload.approved_paper_ids - 用户勾选保留的论文 ID 列表
 * @returns {Promise<object>} - 根据 action 不同返回不同结构
 */
export const submitFeedback = (payload) => {
  const action = payload?.action
  // continue 阶段会触发大模型批量评估，耗时通常显著高于 research
  const timeout = action === 'continue' ? 300000 : 180000

  return apiClient.post('/workflow/feedback', payload, { timeout })
}
