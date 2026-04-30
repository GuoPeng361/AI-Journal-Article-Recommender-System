import { useState, useEffect, useRef, useMemo } from 'react'
import {
  Card, Table, Tag, Input, Button, Progress, Space, Select,
  Typography, Divider, Tooltip, message, Row, Col
} from 'antd'
import {
  PlusOutlined, ReloadOutlined, RocketOutlined, CloseOutlined,
  UnlockOutlined, LockOutlined, DollarOutlined
} from '@ant-design/icons'

const { Title, Text } = Typography

// 中科院分区对应的颜色映射
const ZONE_COLOR_MAP = {
  '1区': 'red',
  '2区': 'orange',
  '3区': 'blue',
  '4区': 'default',
}

// OA 状态对应的 Tag 颜色与标签文字
const OA_STATUS_MAP = {
  gold:    { color: 'gold',    label: 'Gold OA' },
  hybrid:  { color: 'cyan',    label: 'Hybrid OA' },
  bronze:  { color: 'orange',  label: 'Bronze OA' },
  green:   { color: 'green',   label: 'Green OA' },
  closed:  { color: 'default', label: '订阅制' },
  unknown: { color: 'default', label: '未知' },
}

export default function Step2Review({ loading, keywords, papers, onResearch, onContinue }) {
  // ===== 关键词状态（本地可编辑副本）=====
  const [localKeywords, setLocalKeywords] = useState([])
  // ===== 新增关键词输入框的值 =====
  const [inputVisible, setInputVisible] = useState(false)
  const [inputValue, setInputValue] = useState('')
  const inputRef = useRef(null)

  // ===== 表格行选择状态（默认全选）=====
  const [selectedRowKeys, setSelectedRowKeys] = useState([])

  // ===== 操作中状态（区分重新检索和继续评估）=====
  const [researching, setResearching] = useState(false)
  const [continuing, setContinuing] = useState(false)

  // ===== 本地筛选状态（仅影响页面展示，不触发后端请求） =====
  const [selectedJournalFilters, setSelectedJournalFilters] = useState([])
  const [selectedZoneFilters, setSelectedZoneFilters] = useState([])

  // 兜底去重：避免后端偶发重复数据导致 Table rowKey 冲突
  const dedupedPapers = useMemo(() => {
    const result = []
    const seenIds = new Set()

    for (const paper of papers || []) {
      const id = String(paper?.id || '').trim()
      if (!id) {
        result.push(paper)
        continue
      }
      if (seenIds.has(id)) {
        continue
      }
      seenIds.add(id)
      result.push(paper)
    }

    return result
  }, [papers])

  // 当 props 更新时，同步本地状态（重新检索后后台返回新数据）
  useEffect(() => {
    setLocalKeywords(keywords)
  }, [keywords])

  useEffect(() => {
    // 默认全选所有论文
    setSelectedRowKeys(dedupedPapers.map((p) => p.id).filter(Boolean))
    // 每次候选论文刷新时，重置本地筛选条件
    setSelectedJournalFilters([])
    setSelectedZoneFilters([])
  }, [dedupedPapers])

  // 新增关键词输入框显示后自动聚焦
  useEffect(() => {
    if (inputVisible) {
      inputRef.current?.focus()
    }
  }, [inputVisible])

  // ===== 删除关键词 =====
  const handleRemoveKeyword = (tag) => {
    setLocalKeywords((prev) => prev.filter((k) => k !== tag))
  }

  // ===== 确认新增关键词 =====
  const handleAddKeyword = () => {
    const trimmed = inputValue.trim()
    if (!trimmed) {
      setInputVisible(false)
      return
    }
    if (localKeywords.includes(trimmed)) {
      message.warning('该关键词已存在')
    } else if (localKeywords.length >= 10) {
      message.warning('关键词最多添加 10 个')
    } else {
      setLocalKeywords((prev) => [...prev, trimmed])
    }
    setInputValue('')
    setInputVisible(false)
  }

  // ===== 重新检索 =====
  const handleResearch = async () => {
    if (localKeywords.length === 0) {
      message.warning('请至少保留一个关键词再重新检索')
      return
    }
    setResearching(true)
    try {
      await onResearch(localKeywords, selectedRowKeys)
    } catch (err) {
      message.error(`重新检索失败：${err.message}`)
    } finally {
      setResearching(false)
    }
  }

  // ===== 提交 AI 深度评估 =====
  const handleContinue = async () => {
    if (selectedRowKeys.length === 0) {
      message.warning('请至少保留一篇候选论文后再提交')
      return
    }
    setContinuing(true)
    try {
      await onContinue(localKeywords, selectedRowKeys)
    } catch (err) {
      message.error(`提交评估失败：${err.message}`)
    } finally {
      setContinuing(false)
    }
  }

  // ===== 表格列定义 =====
  const columns = [
    {
      title: '论文标题',
      dataIndex: 'title',
      key: 'title',
      ellipsis: true,
      render: (text) => (
        <Tooltip title={text}>
          <Text strong style={{ fontSize: 13 }}>{text}</Text>
        </Tooltip>
      ),
    },
    {
      title: '期刊名称',
      dataIndex: 'Journal Name',
      key: 'journalName',
      width: 160,
      render: (text) => <Text>{text}</Text>,
    },
    {
      title: '中科院分区',
      dataIndex: '中科院分区',
      key: 'zone',
      width: 100,
      align: 'center',
      render: (zone) => (
        <Tag color={ZONE_COLOR_MAP[zone] || 'default'}>{zone || '-'}</Tag>
      ),
    },
    {
      title: '影响因子',
      dataIndex: '2023影响因子',
      key: 'impactFactor',
      width: 100,
      align: 'center',
      render: (val) => (
        <Tag color="geekblue">{val ?? '-'}</Tag>
      ),
    },
    {
      title: 'OA 状态',
      dataIndex: 'oa_status',
      key: 'oa_status',
      width: 110,
      align: 'center',
      render: (status, record) => {
        const cfg = OA_STATUS_MAP[status] || OA_STATUS_MAP['unknown']
        const icon = record.is_oa
          ? <UnlockOutlined style={{ marginRight: 3 }} />
          : <LockOutlined style={{ marginRight: 3 }} />
        return <Tag color={cfg.color}>{icon}{cfg.label}</Tag>
      },
    },
    {
      title: 'APC 费用',
      dataIndex: 'apc',
      key: 'apc',
      width: 130,
      align: 'center',
      render: (val) => (
        val && val !== 'N/A'
          ? <Tag icon={<DollarOutlined />} color="purple">{val}</Tag>
          : <Tag color="default">N/A</Tag>
      ),
    },
    {
      title: '文本相似度',
      dataIndex: 'similarity',
      key: 'similarity',
      width: 160,
      render: (val) => {
        // 将 0~1 的小数转换为 0~100 的百分比
        const percent = Math.round((val ?? 0) * 100)
        // 根据分值设置进度条颜色
        const strokeColor =
          percent >= 80 ? '#52c41a' : percent >= 60 ? '#1677ff' : '#faad14'
        return (
          <Progress
            percent={percent}
            size="small"
            strokeColor={strokeColor}
            style={{ marginBottom: 0 }}
          />
        )
      },
    },
  ]

  // 由当前候选论文动态生成“期刊名称”筛选选项
  const journalFilterOptions = useMemo(() => {
    const names = Array.from(
      new Set(
        (dedupedPapers || [])
          .map((p) => String(p['Journal Name'] || '').trim())
          .filter(Boolean)
      )
    ).sort((a, b) => a.localeCompare(b, 'zh-CN'))

    return names.map((name) => ({ label: name, value: name }))
  }, [dedupedPapers])

  // 由当前候选论文动态生成“中科院分区”筛选选项
  const zoneFilterOptions = useMemo(() => {
    const zones = Array.from(
      new Set(
        (dedupedPapers || [])
          .map((p) => String(p['中科院分区'] || '').trim())
          .filter(Boolean)
      )
    ).sort((a, b) => a.localeCompare(b, 'zh-CN'))

    return zones.map((zone) => ({ label: zone, value: zone }))
  }, [dedupedPapers])

  // 仅在前端本地过滤，不触发网络请求
  const filteredPapers = useMemo(() => {
    return (dedupedPapers || []).filter((paper) => {
      const journalName = String(paper['Journal Name'] || '').trim()
      const zoneName = String(paper['中科院分区'] || '').trim()

      const matchJournal =
        selectedJournalFilters.length === 0 || selectedJournalFilters.includes(journalName)
      const matchZone =
        selectedZoneFilters.length === 0 || selectedZoneFilters.includes(zoneName)

      return matchJournal && matchZone
    })
  }, [dedupedPapers, selectedJournalFilters, selectedZoneFilters])

  // 行选择配置
  const rowSelection = {
    selectedRowKeys,
    onChange: (keys) => setSelectedRowKeys(keys),
    // 全选/取消全选
    selections: [Table.SELECTION_ALL, Table.SELECTION_NONE],
  }

  return (
    <div className="space-y-4">
      {/* ===== 关键词微调区 ===== */}
      <Card
        title={<Title level={5} style={{ margin: 0 }}>🔑 检索关键词（可编辑）</Title>}
        bordered={false}
        className="shadow-sm"
      >
        <div className="flex flex-wrap gap-2 items-center">
          {localKeywords.map((tag) => (
            <Tag
              key={tag}
              closable
              onClose={() => handleRemoveKeyword(tag)}
              closeIcon={<CloseOutlined />}
              color="blue"
              style={{ fontSize: 13, padding: '2px 8px' }}
            >
              {tag}
            </Tag>
          ))}

          {/* 新增关键词输入框 */}
          {inputVisible ? (
            <Input
              ref={inputRef}
              size="small"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onBlur={handleAddKeyword}
              onPressEnter={handleAddKeyword}
              style={{ width: 120 }}
              placeholder="输入后回车确认"
            />
          ) : (
            <Tag
              onClick={() => setInputVisible(true)}
              style={{ cursor: 'pointer', borderStyle: 'dashed' }}
            >
              <PlusOutlined /> 添加关键词
            </Tag>
          )}
        </div>
        <Text type="secondary" className="mt-2 block" style={{ fontSize: 12 }}>
          提示：点击关键词右侧的 × 可删除，点击「添加关键词」可新增，修改后点击「重新检索」生效。
        </Text>
      </Card>

      {/* ===== 候选论文表格区 ===== */}
      <Card
        title={
          <Row justify="space-between" align="middle">
            <Col>
              <Title level={5} style={{ margin: 0 }}>
                📄 候选论文列表（展示 {filteredPapers.length} / 共 {dedupedPapers.length} 篇）
              </Title>
            </Col>
            <Col>
              <Text type="secondary" style={{ fontSize: 12 }}>
                已选中 {selectedRowKeys.length} 篇，取消勾选可剔除不相关论文
              </Text>
            </Col>
          </Row>
        }
        bordered={false}
        className="shadow-sm"
      >
        {/* 本地筛选工具栏：按期刊名称 + 中科院分区过滤当前页面展示 */}
        <Row gutter={[12, 12]} className="mb-3">
          <Col xs={24} md={12}>
            <Text className="block mb-1" type="secondary">期刊名称筛选</Text>
            <Select
              mode="multiple"
              allowClear
              placeholder="选择期刊名称（可多选）"
              options={journalFilterOptions}
              value={selectedJournalFilters}
              onChange={setSelectedJournalFilters}
              style={{ width: '100%' }}
              maxTagCount="responsive"
            />
          </Col>
          <Col xs={24} md={12}>
            <Text className="block mb-1" type="secondary">中科院分区筛选</Text>
            <Select
              mode="multiple"
              allowClear
              placeholder="选择中科院分区（可多选）"
              options={zoneFilterOptions}
              value={selectedZoneFilters}
              onChange={setSelectedZoneFilters}
              style={{ width: '100%' }}
              maxTagCount="responsive"
            />
          </Col>
        </Row>

        <Table
          rowKey="id"
          columns={columns}
          dataSource={filteredPapers}
          rowSelection={rowSelection}
          pagination={{ pageSize: 30, showSizeChanger: false }}
          scroll={{ x: 800 }}
          size="middle"
          loading={loading}
          locale={{ emptyText: '暂无候选论文，请调整关键词后重新检索' }}
        />
      </Card>

      {/* ===== 底部操作区 ===== */}
      <Card bordered={false} className="shadow-sm">
        <Divider style={{ margin: '0 0 16px' }} />
        <div className="flex justify-between items-center flex-wrap gap-3">
          <Space>
            <Text type="secondary">
              当前已保留 <Text strong>{selectedRowKeys.length}</Text> 篇候选论文，
              共 <Text strong>{localKeywords.length}</Text> 个关键词
            </Text>
          </Space>
          <Space size="middle">
            {/* 重新检索按钮 */}
            <Button
              icon={<ReloadOutlined />}
              loading={researching}
              disabled={loading || continuing || localKeywords.length === 0}
              onClick={handleResearch}
            >
              重新检索
            </Button>
            {/* 提交 AI 深度评估按钮 */}
            <Button
              type="primary"
              icon={<RocketOutlined />}
              loading={continuing}
              disabled={loading || researching || selectedRowKeys.length === 0}
              onClick={handleContinue}
            >
              确认候选，交由 AI 深度评估
            </Button>
          </Space>
        </div>
      </Card>
    </div>
  )
}
