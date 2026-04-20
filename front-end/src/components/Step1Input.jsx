import { useState } from 'react'
import { Card, Input, Button, Typography, message } from 'antd'
import { SearchOutlined, FileTextOutlined } from '@ant-design/icons'

const { TextArea } = Input
const { Title, Paragraph, Text } = Typography

// 最少输入字符数限制
const MIN_CHARS = 50

export default function Step1Input({ loading, onStart }) {
  const [abstract, setAbstract] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // 字符数不足时禁用按钮
  const isValid = abstract.trim().length >= MIN_CHARS

  const handleSubmit = async () => {
    if (!isValid) {
      message.warning(`摘要内容至少需要 ${MIN_CHARS} 个字符，请补充完整后再提交。`)
      return
    }
    setSubmitting(true)
    try {
      await onStart(abstract.trim())
    } catch (err) {
      message.error(`启动失败：${err.message}`)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    // 垂直居中布局
    <div className="flex justify-center items-start pt-8">
      <Card
        className="w-full shadow-md"
        style={{ maxWidth: 720 }}
        bordered={false}
      >
        {/* ===== 卡片标题区 ===== */}
        <div className="text-center mb-6">
          <FileTextOutlined style={{ fontSize: 40, color: '#1677ff' }} />
          <Title level={3} className="mt-3 mb-1">
            输入您的论文摘要
          </Title>
          <Paragraph type="secondary">
            粘贴您的英文或中文摘要，AI 将自动提取关键词并匹配最相关的目标期刊。
          </Paragraph>
        </div>

        {/* ===== 摘要输入框 ===== */}
        <TextArea
          value={abstract}
          onChange={(e) => setAbstract(e.target.value)}
          placeholder="请在此粘贴您的论文摘要（至少 50 字）..."
          autoSize={{ minRows: 8, maxRows: 16 }}
          showCount
          maxLength={5000}
          disabled={loading || submitting}
          style={{ fontSize: 14 }}
        />

        {/* ===== 字符数提示 ===== */}
        <div className="mt-2 text-right">
          <Text type={abstract.trim().length < MIN_CHARS ? 'danger' : 'success'}>
            {abstract.trim().length < MIN_CHARS
              ? `还需再输入 ${MIN_CHARS - abstract.trim().length} 个字符`
              : '✓ 字数已满足要求'}
          </Text>
        </div>

        {/* ===== 提交按钮 ===== */}
        <div className="mt-4 flex justify-center">
          <Button
            type="primary"
            size="large"
            icon={<SearchOutlined />}
            loading={submitting || loading}
            disabled={!isValid || loading}
            onClick={handleSubmit}
            style={{ minWidth: 180 }}
          >
            开始智能匹配
          </Button>
        </div>
      </Card>
    </div>
  )
}
