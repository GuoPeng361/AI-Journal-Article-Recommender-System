import { Card, Button, Typography, Tag, Space, Empty, Divider, Badge } from 'antd'
import { TrophyOutlined, RedoOutlined, StarFilled, UnlockOutlined, LockOutlined, DollarOutlined } from '@ant-design/icons'

// OA 状态对应的配置
const OA_STATUS_MAP = {
  gold:    { color: 'gold',    label: 'Gold OA' },
  hybrid:  { color: 'cyan',    label: 'Hybrid OA' },
  bronze:  { color: 'orange',  label: 'Bronze OA' },
  green:   { color: 'green',   label: 'Green OA' },
  closed:  { color: 'default', label: '订阅制' },
  unknown: { color: 'default', label: '未知' },
}

const { Title, Text, Paragraph } = Typography

// 根据排名返回奖牌颜色
const RANK_CONFIG = [
  { color: '#FFD700', label: '🥇 第 1 名' },
  { color: '#C0C0C0', label: '🥈 第 2 名' },
  { color: '#CD7F32', label: '🥉 第 3 名' },
]

// 根据总分返回颜色
const getScoreColor = (score) => {
  if (score >= 90) return '#52c41a'
  if (score >= 75) return '#1677ff'
  if (score >= 60) return '#faad14'
  return '#ff4d4f'
}

export default function Step3Result({ recommendations, onReset }) {
  if (!recommendations || recommendations.length === 0) {
    return (
      <div className="text-center py-16">
        <Empty description="暂无推荐结果" />
        <Button
          type="primary"
          icon={<RedoOutlined />}
          onClick={onReset}
          className="mt-6"
        >
          重新开始新匹配
        </Button>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* ===== 页面标题 ===== */}
      <div className="text-center mb-6">
        <TrophyOutlined style={{ fontSize: 36, color: '#FFD700' }} />
        <Title level={3} className="mt-2 mb-1">
          AI 推荐结果
        </Title>
        <Text type="secondary">
          以下是根据您的摘要，AI 综合评估后推荐的最佳目标期刊列表
        </Text>
      </div>

      {/* ===== 推荐卡片列表 ===== */}
      {recommendations.map((item, index) => {
        const rankCfg = RANK_CONFIG[index] || null
        const scoreColor = getScoreColor(item['Total Score'] ?? 0)

        return (
          <Card
            key={item['Journal Name'] || index}
            bordered={false}
            className="shadow-md"
            style={{
              // 前三名添加左侧高亮边框
              borderLeft: rankCfg ? `4px solid ${rankCfg.color}` : '4px solid #d9d9d9',
            }}
          >
            <div className="flex flex-col gap-3">
              {/* ===== 顶部：排名、期刊名、总分 ===== */}
              <div className="flex justify-between items-center flex-wrap gap-3">
                <Space align="center" size="middle">
                  {/* 排名徽章 */}
                  {rankCfg ? (
                    <Tag
                      color={rankCfg.color}
                      style={{ color: '#333', fontWeight: 700, fontSize: 13 }}
                    >
                      {rankCfg.label}
                    </Tag>
                  ) : (
                    <Tag>第 {index + 1} 名</Tag>
                  )}

                  {/* 期刊名称 */}
                  <Title level={4} style={{ margin: 0 }}>
                    {item['Journal Name'] || '未知期刊'}
                  </Title>
                </Space>

                {/* 总分（大号彩色字体）*/}
                <div className="flex items-baseline gap-1">
                  <StarFilled style={{ color: scoreColor, fontSize: 18 }} />
                  <span
                    style={{
                      fontSize: 36,
                      fontWeight: 900,
                      color: scoreColor,
                      lineHeight: 1,
                    }}
                  >
                    {item['Total Score'] ?? '--'}
                  </span>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    / 100
                  </Text>
                </div>
              </div>

              {/* ===== 期刊指标标签行 ===== */}
              <Space wrap size={[6, 6]}>
                {item['中科院分区'] && item['中科院分区'] !== 'N/A' && (
                  <Tag color={{ '1区': 'red', '2区': 'orange', '3区': 'blue', '4区': 'default' }[item['中科院分区']] || 'default'}>
                    中科院 {item['中科院分区']}
                  </Tag>
                )}
                {item['JCR分区'] && item['JCR分区'] !== 'N/A' && (
                  <Tag color="geekblue">JCR {item['JCR分区']}</Tag>
                )}
                {item['2023影响因子'] && item['2023影响因子'] !== 'N/A' && (
                  <Tag color="volcano">IF {item['2023影响因子']}</Tag>
                )}
                {/* OA 状态 */}
                {(() => {
                  const status = item['oa_status'] || 'unknown'
                  const cfg = OA_STATUS_MAP[status] || OA_STATUS_MAP['unknown']
                  return (
                    <Tag color={cfg.color}>
                      {item['is_oa']
                        ? <UnlockOutlined style={{ marginRight: 3 }} />
                        : <LockOutlined style={{ marginRight: 3 }} />}
                      {cfg.label}
                    </Tag>
                  )
                })()}
                {/* APC 费用 */}
                {item['apc'] && item['apc'] !== 'N/A' && (
                  <Tag icon={<DollarOutlined />} color="purple">{item['apc']}</Tag>
                )}
              </Space>

              <Divider style={{ margin: '4px 0' }} />

              {/* ===== 推荐理由 ===== */}
              <div>
                <Text strong style={{ fontSize: 13 }}>
                  📝 推荐理由
                </Text>
                <div
                  className="mt-2 p-3 rounded"
                  style={{
                    background: '#f5f5f5',
                    border: '1px solid #e8e8e8',
                    fontSize: 13,
                    lineHeight: 1.8,
                    color: '#595959',
                  }}
                >
                  {item['Reason'] || '暂无推荐理由'}
                </div>
              </div>
            </div>
          </Card>
        )
      })}

      {/* ===== 底部操作区 ===== */}
      <div className="text-center pt-4 pb-8">
        <Divider />
        <Button
          size="large"
          icon={<RedoOutlined />}
          onClick={onReset}
          style={{ minWidth: 200 }}
        >
          重新开始新匹配
        </Button>
      </div>
    </div>
  )
}
