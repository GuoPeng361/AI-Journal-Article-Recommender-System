# AI 期刊投递推荐助手 / AI Journal Recommender

> 本工具**原样提供，不负责任**。  
> This tool is presented **AS IS**, and the authors **SHALL NOT BE HELD LIABLE**.

---

## 项目简介

本工具根据您输入的论文摘要，智能推荐**在主题和水平上均合适**的目标期刊，适用于**各学科**论文，对**高水平**论文效果尤佳。

### 工作流程

```
输入摘要
   │
   ▼
① 关键词提取          本地 KeyBERT + SPECTER2 模型，从摘要中自动提取学术关键词
   │
   ▼
② OpenAlex 检索       依据关键词跨被引区间并发检索候选论文
   │
   ▼
③ 语义相似度排序       SPECTER2 向量化 + 余弦相似度，筛选 TOP-K 篇候选论文
   │
   ▼
④ 补充期刊元数据       从本地 CSV 匹配中科院分区、JCR 分区、影响因子等信息
   │
   ▼
⑤ 人工审批（可选）     前端展示候选论文，用户可修改关键词重新检索或直接继续
   │
   ▼
⑥ 豆包大模型评分       结合期刊质量与主题匹配度综合打分，输出中文推荐理由
   │
   ▼
⑦ 返回推荐结果         按综合评分降序展示目标期刊列表
```

---

## 环境要求

| 运行时 | 推荐版本 |
|--------|---------|
| Python | **3.10 – 3.12** |
| Node.js | **18.x – 22.x（LTS）** |
| npm | 9.x 及以上 |

---

## 项目结构

```
AI-Journal-Recommender/
├── 总分区表.csv            # 期刊分区 / 影响因子本地数据库
├── readme.md
├── back-end/
│   ├── config.py           # ⭐ 全局配置（API Key、模型、检索参数等）
│   ├── main.py             # FastAPI 应用 + LangGraph 工作流
│   ├── embedder.py         # 关键词提取 & 语义向量化
│   ├── searcher.py         # OpenAlex 检索 & 期刊信息补充
│   ├── scorer.py           # 豆包 AI 翻译 / 评分
│   └── requirements.txt
└── front-end/
    ├── src/
    │   ├── App.jsx
    │   ├── components/     # Step1Input / Step2Review / Step3Result
    │   └── services/api.js
    ├── package.json
    └── vite.config.js
```

---

## 后端配置

启动后端前，请先编辑 `back-end/config.py`：

### 1. 豆包 API Key（必填）

```python
# back-end/config.py
ARK_API_KEY = "your-api-key-here"   # 填入您的豆包 Ark API Key
```

- 程序**优先**使用此处填写的值；若留空，则自动读取系统环境变量 `ARK_API_KEY`。
- API Key 申请与配置说明：https://www.volcengine.com/docs/82379/1399008

### 2. 模型与接口地址（按需修改）

```python
ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
ARK_MODEL    = "doubao-seed-1-8-251228"
```

### 3. 检索参数（可选调整）

```python
PER_RANGE_COUNT  = 10    # 每个被引区间最多抓取的论文数
TOP_K_PAPERS     = 20    # 语义筛选后保留的候选论文数
SIMILARITY_WEIGHT = 5.0  # 加权排序中相似度的权重
```

### 4. 期刊数据库

`总分区表.csv` 须放置在**项目根目录**（与 `back-end/` 同级），路径已在 `config.py` 中自动解析，无需手动修改。总分区表为23年的，最新的需手动下载替换。

---

## 启动方式

### 后端

```bash
cd back-end
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

> 首次运行会自动从 HuggingFace 镜像（hf-mirror.com）下载 `allenai/specter2_base` 模型（约 440 MB），请确保网络畅通。

### 前端

```bash
cd front-end
npm install
npm run dev
```

前端默认运行于 http://localhost:5173，开发模式下 `/api` 请求自动代理至 `http://localhost:8000`。

### 生产构建

```bash
cd front-end
npm run build   # 产物输出至 front-end/dist/
```

---

## 接口说明

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/workflow/start` | 传入摘要，启动推荐流程，返回关键词与候选论文 |
| POST | `/api/workflow/feedback` | 提交人工审批结果，恢复工作流并返回最终推荐 |

---

## 主要依赖

### 后端

| 包 | 用途 |
|----|------|
| fastapi / uvicorn | Web 框架 |
| langgraph | Human-in-the-loop 工作流引擎 |
| sentence-transformers | SPECTER2 语义向量化 |
| keybert | 关键词提取 |
| volcengine-python-sdk[ark] | 豆包大模型调用 |
| scikit-learn | 余弦相似度计算 |
| requests | OpenAlex API 请求 |

### 前端

| 包 | 用途 |
|----|------|
| React 18 | UI 框架 |
| Ant Design 5 | 组件库 |
| Vite 5 | 构建工具 |
| Tailwind CSS 3 | 原子化样式 |
| axios | HTTP 请求 |
