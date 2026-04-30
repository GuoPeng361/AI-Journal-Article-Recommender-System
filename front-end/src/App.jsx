import { useState } from 'react'
import { ConfigProvider, Layout, Steps, Spin, Typography, theme } from 'antd'
import { ExperimentOutlined, AuditOutlined, TrophyOutlined } from '@ant-design/icons'
import zhCN from 'antd/locale/zh_CN'
import { startWorkflow, submitFeedback } from './services/api'
import Step1Input from './components/Step1Input'
import Step2Review from './components/Step2Review'
import Step3Result from './components/Step3Result'

const { Header, Content } = Layout
const { Title } = Typography

// 顶部步骤条配置
const STEPS = [
  { title: '输入摘要', icon: <ExperimentOutlined /> },
  { title: '审核候选', icon: <AuditOutlined /> },
  { title: '推荐结果', icon: <TrophyOutlined /> },
]

export default function App() {
  // ========== 全局状态 ==========
  const [step, setStep] = useState(1)             // 当前步骤：1 | 2 | 3
  const [threadId, setThreadId] = useState(null)  // 后台 LangGraph 线程 ID
  const [abstract, setAbstract] = useState('')    // 用户输入的摘要
  const [keywords, setKeywords] = useState([])    // 检索关键词列表
  const [candidatePapers, setCandidatePapers] = useState([]) // 候选论文列表
  const [recommendations, setRecommendations] = useState([]) // 最终推荐结果
  const [loading, setLoading] = useState(false)   // 全局加载状态
  const [loadingTip, setLoadingTip] = useState('') // 加载提示文案

  // ========== Step1 -> Step2：启动检索 ==========
  const handleStart = async (inputAbstract, targetJournals = []) => {
    setLoading(true)
    setLoadingTip('正在检索相关文献，请稍候...')
    try {
      const data = await startWorkflow(inputAbstract, targetJournals)
      setAbstract(inputAbstract)
      setThreadId(data.thread_id)
      setKeywords(data.keywords || [])
      setCandidatePapers(data.papers || [])
      setStep(2)
    } catch (err) {
      // 错误已由 api.js 拦截器统一包装，此处直接使用 err.message
      throw err
    } finally {
      setLoading(false)
      setLoadingTip('')
    }
  }

  // ========== Step2 重新检索 ==========
  const handleResearch = async (currentKeywords, approvedIds) => {
    setLoading(true)
    setLoadingTip('正在根据新关键词重新检索，请稍候...')
    try {
      const data = await submitFeedback({
        thread_id: threadId,
        action: 'research',
        keywords: currentKeywords,
        approved_paper_ids: approvedIds,
      })
      setKeywords(currentKeywords)
      setCandidatePapers(data.papers || [])
    } catch (err) {
      throw err
    } finally {
      setLoading(false)
      setLoadingTip('')
    }
  }

  // ========== Step2 -> Step3：提交 AI 评分 ==========
  const handleContinue = async (currentKeywords, approvedIds) => {
    setLoading(true)
    setLoadingTip('AI 正在深度评估候选期刊，请稍候...')
    try {
      const data = await submitFeedback({
        thread_id: threadId,
        action: 'continue',
        keywords: currentKeywords,
        approved_paper_ids: approvedIds,
      })
      setRecommendations(data.recommendations || [])
      setStep(3)
    } catch (err) {
      throw err
    } finally {
      setLoading(false)
      setLoadingTip('')
    }
  }

  // ========== Step3 -> Step1：重置所有状态 ==========
  const handleReset = () => {
    setStep(1)
    setThreadId(null)
    setAbstract('')
    setKeywords([])
    setCandidatePapers([])
    setRecommendations([])
  }

  return (
    <ConfigProvider locale={zhCN} theme={{ algorithm: theme.defaultAlgorithm }}>
      <Layout className="min-h-screen bg-gray-50">
        {/* ===== 顶部导航栏 ===== */}
        <Header className="flex items-center px-8" style={{ background: '#001529' }}>
          <Title level={4} style={{ color: '#fff', margin: 0 }}>
            🎓 AI 论文期刊推荐系统
          </Title>
        </Header>

        <Content className="px-8 py-6">
          {/* ===== 步骤条 ===== */}
          <div className="max-w-4xl mx-auto mb-8">
            <Steps
              current={step - 1}
              items={STEPS}
              size="default"
            />
          </div>

          {/* ===== 主内容区（全局 Spin 包裹）===== */}
          <Spin spinning={loading} tip={loadingTip} size="large">
            <div className="max-w-5xl mx-auto">
              {step === 1 && (
                <Step1Input
                  loading={loading}
                  onStart={handleStart}
                />
              )}
              {step === 2 && (
                <Step2Review
                  loading={loading}
                  keywords={keywords}
                  papers={candidatePapers}
                  onResearch={handleResearch}
                  onContinue={handleContinue}
                />
              )}
              {step === 3 && (
                <Step3Result
                  recommendations={recommendations}
                  onReset={handleReset}
                />
              )}
            </div>
          </Spin>
        </Content>
      </Layout>
    </ConfigProvider>
  )
}
