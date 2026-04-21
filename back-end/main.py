#!/usr/bin/env python
# coding: utf-8
"""
main.py - FastAPI + LangGraph 重构版
AI 期刊推荐系统：基于人工审批（Human-in-the-loop）的前后端分离架构
"""

# 必须最先执行，设置 HuggingFace 镜像（须在导入 transformers 前生效）
import config  # noqa: F401

import uuid
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from typing_extensions import TypedDict

import json

from embedder import extract_keywords, embed_text, compute_similarity
from searcher import search_openalex, enrich_with_journal_info, _process_paper
from scorer import get_client, translate_to_english  # 新增：导入翻译函数
from config import TOP_K_PAPERS, ARK_BASE_URL, ARK_MODEL, get_ark_api_key


# ══════════════════════════════════════════════════════════════════════════════
# 1. LangGraph 状态定义 (State)
# ══════════════════════════════════════════════════════════════════════════════

class RecommenderState(TypedDict):
    """推荐工作流的完整状态，贯穿整个 LangGraph 生命周期"""
    abstract: str                      # 用户初始输入的摘要
    keywords: list[str]                # 提取出的或用户修改后的关键词
    candidate_papers: list[dict]       # 初步检索并补充了信息的论文列表
    approved_paper_ids: list[str]      # 前端审批后保留的论文 ID
    user_action: str                   # 前端审批动作："continue" 或 "research"
    final_recommendations: list[dict]  # 大模型打分后的最终结果


# ══════════════════════════════════════════════════════════════════════════════
# 2. 豆包大模型调用占位函数（Mock，可替换为真实 SDK 实现）
# ══════════════════════════════════════════════════════════════════════════════

def doubao_evaluate_and_sort(abstract: str, papers: list[dict]) -> list[dict]:
    """
    调用豆包大模型对候选论文进行评分和排序。

    返回格式（在原 paper 字段基础上追加）：
        Total Score (float):  大模型综合评分，0-100 分
        Reason (str):         大模型输出的中文推荐理由
    """
    papers_summary = "\n".join(
        f"[{i+1}] 标题: {p.get('title', 'N/A')}\n"
        f"    期刊: {p.get('Journal Name', 'N/A')}\n"
        f"    中科院分区: {p.get('中科院分区', 'N/A')}\n"
        f"    JCR分区: {p.get('JCR分区', 'N/A')}\n"
        f"    2023影响因子: {p.get('2023影响因子', 'N/A')}\n"
        f"    被引量: {p.get('Citations', 0)}\n"
        f"    摘要: {str(p.get('Abstract', ''))[:400]}"
        for i, p in enumerate(papers)
    )

    prompt = (
        f"你是一位学术期刊推荐专家。请根据用户的论文摘要，对以下候选论文的目标期刊进行综合评分和推荐理由分析。\n\n"
        f"用户摘要：\n{abstract}\n\n"
        f"候选论文列表：\n{papers_summary}\n\n"
        "请为每篇论文的目标期刊打综合评分（0-100分，结合期刊质量与主题匹配度），"
        "并给出简短的中文推荐理由（说明该期刊与用户研究方向的匹配程度，50字以内）。\n"
        "只返回 JSON 数组，不要任何其他内容，格式如下：\n"
        '[{"index": 1, "score": 85.0, "reason": "该期刊专注于...与您的研究高度匹配"}]'
    )

    print("[doubao_evaluate_and_sort] 正在调用豆包大模型评分...")
    response = get_client().chat.completions.create(
        model=ARK_MODEL,
        messages=[{"role": "user", "content": prompt}],
    )
    usage = response.usage
    print(f"[Token 用量 - 期刊评分] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")

    raw = response.choices[0].message.content.strip()
    # 去除可能的 markdown 代码块包裹
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
    scores = json.loads(raw)

    result = []
    for item in scores:
        idx = item["index"] - 1
        if 0 <= idx < len(papers):
            enriched = dict(papers[idx])
            enriched["Total Score"] = item["score"]
            enriched["Reason"] = item["reason"]
            result.append(enriched)

    result.sort(key=lambda x: x.get("Total Score", 0), reverse=True)
    return result


# ══════════════════════════════════════════════════════════════════════════════
# 3. LangGraph 节点定义 (Nodes)
# ══════════════════════════════════════════════════════════════════════════════

def search_node(state: RecommenderState) -> dict:
    """
    检索节点：
    1. 若 state 中无关键词则自动从摘要提取，否则沿用用户修改后的关键词
    2. 调用 OpenAlex 并发检索候选论文
    3. 计算每篇论文与用户摘要的向量相似度，筛选 TOP_K_PAPERS 篇
    4. 从本地 CSV 补充期刊分区、影响因子等信息
    """
    print("\n" + "═" * 60)
    print("[search_node] ▶ 节点启动")

    abstract = state["abstract"]
    print(f"[search_node] 输入摘要（前100字）：{abstract[:100]}...")

    # ── 优化1：翻译前置 ──────────────────────────────────────────────────────
    # 若摘要含中文，先翻译为英文，避免 OpenAlex 检索中文关键词召回为空
    english_abstract = translate_to_english(abstract)
    print(f"[search_node] 英文摘要（前100字）：{english_abstract[:100]}...")
    # ────────────────────────────────────────────────────────────────────────

    # 优先使用 state 中已有关键词（支持用户修改后重新检索）
    existing_keywords = state.get("keywords")
    if existing_keywords:
        keywords = existing_keywords
        print(f"[search_node] 使用用户提供的关键词：{keywords}")
    else:
        print("[search_node] 未检测到关键词，开始从英文摘要中自动提取...")
        # 使用英文摘要提取关键词，确保检索词为英文
        keywords = extract_keywords(english_abstract)
        print(f"[search_node] 关键词提取完成：{keywords}")

    # 调用 OpenAlex 检索原始论文列表
    print(f"[search_node] 正在调用 OpenAlex 检索，关键词：{keywords}")
    raw_papers = search_openalex(keywords)
    print(f"[search_node] OpenAlex 返回原始论文数：{len(raw_papers)} 篇")

    # 计算用户摘要的向量表示，用于后续相似度比较
    # 使用英文摘要向量化，与论文向量空间一致
    print("[search_node] 正在对英文摘要进行向量化...")
    user_vec = embed_text(english_abstract)
    print("[search_node] 摘要向量化完成")

    # 并发向量化每篇论文并计算相似度
    print(f"[search_node] 正在并发计算 {len(raw_papers)} 篇论文的相似度...")
    processed: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(_process_paper, paper, user_vec): paper
            for paper in raw_papers
        }
        for future in as_completed(futures):
            result = future.result()
            if result is not None:
                processed.append(result)

    print(f"[search_node] 有效论文（含摘要）数：{len(processed)} 篇")

    # 按相似度降序排列，取前 TOP_K_PAPERS 篇
    processed.sort(key=lambda x: x.get("similarity", 0), reverse=True)
    candidate_papers = processed[:TOP_K_PAPERS]
    print(f"[search_node] 取相似度 TOP {TOP_K_PAPERS} 篇：")
    for i, p in enumerate(candidate_papers):
        print(f"  [{i+1}] 相似度={p.get('similarity', 0):.4f} | 标题={p.get('title', 'N/A')[:60]}")

    # 从本地期刊数据库补充分区、影响因子等信息
    print("[search_node] 正在从本地 CSV 补充期刊信息...")
    candidate_papers = enrich_with_journal_info(candidate_papers)
    print("[search_node] 期刊信息补充完成")
    print("[search_node] ◀ 节点完成，候选论文已写入 state")
    print("═" * 60)

    return {
        "keywords": keywords,
        "candidate_papers": candidate_papers,
    }


def human_review_node(state: RecommenderState) -> dict:
    """
    人工审批节点（空节点）：
    本节点不执行任何逻辑，仅作为 LangGraph 断点位置占位符。
    图在执行到本节点之前（interrupt_before）自动暂停，等待前端用户反馈。
    前端反馈通过 /api/workflow/feedback 接口写入状态后，图从此处恢复执行。
    """
    print("\n" + "─" * 60)
    print("[human_review_node] ▶ 节点执行（断点已跳过，正在恢复流程）")
    print(f"[human_review_node] 用户动作：{state.get('user_action', '未设置')}")
    print(f"[human_review_node] 当前关键词：{state.get('keywords', [])}")
    print(f"[human_review_node] 审批保留论文 ID：{state.get('approved_paper_ids', [])}")
    print("─" * 60)
    pass


def llm_eval_node(state: RecommenderState) -> dict:
    """
    大模型评估节点：
    1. 根据用户审批保留的论文 ID 过滤候选论文（未指定则保留全部）
    2. 调用豆包大模型对过滤后的论文进行评分和排序
    3. 将带评分的最终结果写入 final_recommendations
    """
    print("\n" + "═" * 60)
    print("[llm_eval_node] ▶ 节点启动")

    candidate_papers = state.get("candidate_papers", [])
    approved_ids = state.get("approved_paper_ids", [])
    print(f"[llm_eval_node] 候选论文总数：{len(candidate_papers)} 篇")
    print(f"[llm_eval_node] 用户审批保留的论文 ID：{approved_ids if approved_ids else '（未指定，保留全部）'}")

    # 若用户指定了保留列表，则按 ID 过滤；否则保留全部候选论文
    if approved_ids:
        filtered_papers = [p for p in candidate_papers if p.get("id") in approved_ids]
        print(f"[llm_eval_node] 过滤后剩余论文数：{len(filtered_papers)} 篇")
    else:
        filtered_papers = candidate_papers
        print(f"[llm_eval_node] 未过滤，送入评分论文数：{len(filtered_papers)} 篇")

    # 调用大模型评分（当前为 Mock，可替换为上方注释的真实 SDK 调用）
    print("[llm_eval_node] 正在调用豆包大模型进行评分排序...")
    final_recommendations = doubao_evaluate_and_sort(state["abstract"], filtered_papers)
    print(f"[llm_eval_node] 评分完成，最终推荐结果 {len(final_recommendations)} 篇：")
    for i, r in enumerate(final_recommendations):
        print(
            f"  [{i+1}] 评分={r.get('llm_score', 'N/A')} "
            f"| 期刊={r.get('Journal Name', 'N/A')} "
            f"| 标题={str(r.get('title', 'N/A'))[:50]}"
        )
    print("[llm_eval_node] ◀ 节点完成")
    print("═" * 60)

    return {"final_recommendations": final_recommendations}


# ══════════════════════════════════════════════════════════════════════════════
# 4. 条件路由 (Conditional Edges)
# ══════════════════════════════════════════════════════════════════════════════

def route_after_human(state: RecommenderState) -> str:
    """
    根据用户审批动作决定下一步走向：
    - "research" → 回到 search_node 重新检索（关键词已由前端更新）
    - "continue" → 进入 llm_eval_node 进行大模型评分
    """
    action = state.get("user_action")
    if action == "research":
        print(f"[route_after_human] 路由决策：用户选择重新检索 → search_node")
        return "search_node"
    print(f"[route_after_human] 路由决策：用户选择继续评分 → llm_eval_node")
    return "llm_eval_node"


# ══════════════════════════════════════════════════════════════════════════════
# 5. LangGraph 图的构建与编译
# ══════════════════════════════════════════════════════════════════════════════

# 内存 Checkpointer：为每个 thread_id 独立保存状态快照，支持多会话并发
_memory_checkpointer = MemorySaver()

_builder = StateGraph(RecommenderState)

# 注册节点
_builder.add_node("search_node",       search_node)
_builder.add_node("human_review_node", human_review_node)
_builder.add_node("llm_eval_node",     llm_eval_node)

# 设置入口节点
_builder.set_entry_point("search_node")

# 静态边：检索完成后进入人工审批节点
_builder.add_edge("search_node", "human_review_node")

# 条件边：人工审批节点后根据用户动作分流
_builder.add_conditional_edges(
    "human_review_node",
    route_after_human,
    {
        "search_node":   "search_node",    # 重新检索
        "llm_eval_node": "llm_eval_node",  # 进入评分
    },
)

# 评分完成后结束
_builder.add_edge("llm_eval_node", END)

# 编译图：设置断点在 human_review_node 之前（图执行到此处自动暂停）
graph = _builder.compile(
    checkpointer=_memory_checkpointer,
    interrupt_before=["human_review_node"],
)


# ══════════════════════════════════════════════════════════════════════════════
# 6. FastAPI 应用与接口定义
# ══════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="AI 期刊推荐系统",
    description="基于 LangGraph + FastAPI 的学术期刊智能推荐服务（含人工审批流程）",
    version="2.0.0",
)

# 允许前端跨域访问（开发阶段放开全部来源，生产环境请收窄 allow_origins）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic 请求模型 ─────────────────────────────────────────────────────────

class StartRequest(BaseModel):
    abstract: str  # 用户输入的论文摘要（支持中英文）


class FeedbackRequest(BaseModel):
    thread_id: str                      # 会话 ID（由 /start 接口返回）
    action: str                         # 审批动作："continue" 或 "research"
    keywords: list[str] = []            # 用户修改后的关键词（action="research" 时生效）
    approved_paper_ids: list[str] = []  # 用户审批保留的论文 ID 列表


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def _serialize_papers(papers: list[dict]) -> list[dict]:
    """
    将论文列表序列化为 JSON 安全格式。
    主要处理 numpy scalar（如 float32）等无法直接 JSON 序列化的类型。
    """
    result = []
    for paper in papers:
        serialized = {}
        for k, v in paper.items():
            if hasattr(v, "item"):  # numpy scalar → Python 原生类型
                v = v.item()
            serialized[k] = v
        result.append(serialized)
    return result


# ── 接口 1：启动工作流 ────────────────────────────────────────────────────────

@app.post("/api/workflow/start")
async def start_workflow(req: StartRequest):
    """
    启动推荐工作流。

    流程：
    1. 为本次会话生成唯一 thread_id
    2. 以用户摘要为初始状态启动 LangGraph
    3. 图执行 search_node 后，在 human_review_node 之前自动暂停
    4. 返回 thread_id、提取的关键词和候选论文列表，供前端展示审批

    返回示例：
        {
            "thread_id": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
            "keywords": ["retrieval augmented generation", "llm"],
            "papers": [{ "title": "...", "similarity": 0.92, ... }]
        }
    """
    if not req.abstract.strip():
        raise HTTPException(status_code=400, detail="摘要内容不能为空")

    thread_id = str(uuid.uuid4())
    run_config = {"configurable": {"thread_id": thread_id}}

    print(f"\n{'*' * 60}")
    print(f"[/api/workflow/start] 收到请求，thread_id={thread_id}")
    print(f"[/api/workflow/start] 摘要（前100字）：{req.abstract[:100]}...")

    # 启动图，graph.invoke 会在断点处自动暂停并返回
    graph.invoke({"abstract": req.abstract}, config=run_config)

    # 读取断点处的最新状态快照
    snapshot = graph.get_state(run_config)
    state_values = snapshot.values

    print(f"[/api/workflow/start] 图已暂停于断点，准备返回前端")
    print(f"[/api/workflow/start] 关键词：{state_values.get('keywords', [])}")
    print(f"[/api/workflow/start] 候选论文数：{len(state_values.get('candidate_papers', []))} 篇")
    print(f"{'*' * 60}\n")

    return {
        "thread_id": thread_id,
        "keywords":  state_values.get("keywords", []),
        "papers":    _serialize_papers(state_values.get("candidate_papers", [])),
    }


# ── 接口 2：提交人工审批反馈并恢复工作流 ──────────────────────────────────────

@app.post("/api/workflow/feedback")
async def submit_feedback(req: FeedbackRequest):
    """
    提交人工审批反馈，恢复暂停的工作流。

    流程：
    1. 校验 thread_id 对应的会话是否存在
    2. 将用户的 action / keywords / approved_paper_ids 写入当前状态
       （as_node="human_review_node"，使路由逻辑能正确读取到新状态）
    3. 调用 graph.invoke(None) 从断点处恢复执行
    4. 根据执行结果判断返回类型：
       - action="research"：图重新执行 search_node 并再次暂停，返回新论文列表
       - action="continue"：图执行 llm_eval_node 完成评分，返回最终推荐结果

    返回示例（重新检索）：
        { "step": "review", "keywords": [...], "papers": [...] }

    返回示例（评分完毕）：
        { "step": "final", "recommendations": [...] }
    """
    if req.action not in ("continue", "research"):
        raise HTTPException(status_code=400, detail="action 必须为 'continue' 或 'research'")

    run_config = {"configurable": {"thread_id": req.thread_id}}

    print(f"\n{'*' * 60}")
    print(f"[/api/workflow/feedback] 收到请求，thread_id={req.thread_id}")
    print(f"[/api/workflow/feedback] 用户动作：{req.action}")
    print(f"[/api/workflow/feedback] 传入关键词：{req.keywords}")
    print(f"[/api/workflow/feedback] 审批保留论文 ID：{req.approved_paper_ids}")

    # 校验会话是否存在
    snapshot = graph.get_state(run_config)
    if not snapshot or not snapshot.values:
        raise HTTPException(
            status_code=404,
            detail=f"未找到 thread_id '{req.thread_id}' 对应的会话，请先调用 /start 接口",
        )

    # 构造需要更新的状态字段
    state_update: dict[str, Any] = {"user_action": req.action}
    if req.action == "research" and req.keywords:
        # 将用户修改后的关键词写入，search_node 下次执行时会优先使用这些关键词
        state_update["keywords"] = req.keywords
    if req.approved_paper_ids:
        state_update["approved_paper_ids"] = req.approved_paper_ids

    print(f"[/api/workflow/feedback] 即将写入 state 的字段：{list(state_update.keys())}")

    # 将前端反馈写入状态，as_node 指定为 human_review_node，
    # 使 LangGraph 将此次更新视为 human_review_node 的输出，路由逻辑随即生效
    graph.update_state(run_config, state_update, as_node="human_review_node")
    print("[/api/workflow/feedback] state 更新完成，准备恢复图执行...")

    # 从当前断点恢复执行（传 None 表示继续，不重新注入初始状态）
    graph.invoke(None, config=run_config)

    # 读取执行完成后的最新状态
    final_snapshot = graph.get_state(run_config)
    state_values = final_snapshot.values

    if state_values.get("final_recommendations"):
        # 流程已完成（action="continue"）：返回大模型评分与推荐结果
        print(f"[/api/workflow/feedback] 流程完成，返回最终推荐结果 {len(state_values['final_recommendations'])} 篇")
        print(f"{'*' * 60}\n")
        return {
            "step":            "final",
            "recommendations": _serialize_papers(state_values["final_recommendations"]),
        }
    else:
        # 流程再次暂停于断点（action="research"）：返回新一轮候选论文
        print(f"[/api/workflow/feedback] 重新检索完成，返回新候选论文 {len(state_values.get('candidate_papers', []))} 篇")
        print(f"{'*' * 60}\n")
        return {
            "step":     "review",
            "keywords": state_values.get("keywords", []),
            "papers":   _serialize_papers(state_values.get("candidate_papers", [])),
        }