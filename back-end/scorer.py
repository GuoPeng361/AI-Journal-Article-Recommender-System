#!/usr/bin/env python
# coding: utf-8
"""
scorer.py - 豆包 AI 评分：异步翻译、批处理 CoT 评分、排序
"""

import asyncio
import json
import time
from typing import Any

from cachetools import TTLCache
from volcenginesdkarkruntime import Ark

from config import ARK_BASE_URL, ARK_MODEL, SIMILARITY_WEIGHT, get_ark_api_key

# ── 客户端单例 ────────────────────────────────────────────────────────────────
_client: Ark | None = None

try:
    from volcenginesdkarkruntime import AsyncArk
except ImportError:
    AsyncArk = None

_async_client = None


# ── 本地缓存 ──────────────────────────────────────────────────────────────────
TRANSLATION_CACHE: TTLCache = TTLCache(maxsize=256, ttl=3600)

def get_client() -> Ark:
    global _client
    if _client is None:
        _client = Ark(base_url=ARK_BASE_URL, api_key=get_ark_api_key())
    return _client


def get_async_client():
    global _async_client
    if AsyncArk is None:
        return None
    if _async_client is None:
        _async_client = AsyncArk(base_url=ARK_BASE_URL, api_key=get_ark_api_key())
    return _async_client


async def chat_completion_async(messages: list[dict[str, str]], model: str = ARK_MODEL):
    """优先使用异步 SDK；若环境不支持则自动退化为线程池执行同步 SDK。"""
    async_client = get_async_client()
    if async_client is not None:
        return await async_client.chat.completions.create(model=model, messages=messages)
    return await asyncio.to_thread(
        get_client().chat.completions.create,
        model=model,
        messages=messages,
    )


def _strip_markdown_json_block(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return text.strip()


# ── 翻译 ──────────────────────────────────────────────────────────────────────

async def translate_to_english(text: str) -> str:
    """若输入包含中文，自动调用豆包翻译为英文学术摘要"""
    if not any('\u4e00' <= c <= '\u9fff' for c in text):
        return text

    cache_key = text.strip()
    if cache_key in TRANSLATION_CACHE:
        return str(TRANSLATION_CACHE[cache_key])

    print('\n检测到中文输入，翻译中...')
    start = time.time()
    completion = await chat_completion_async(
        messages=[
            {
                "role": "system",
                "content": "你是一位学术翻译专家。请将用户输入的中文论文摘要翻译为规范的英文学术摘要，保留专业术语，只输出翻译结果，不要任何解释。",
            },
            {"role": "user", "content": text},
        ]
    )
    result = completion.choices[0].message.content.strip()
    usage = completion.usage
    print(f"翻译完成，耗时: {time.time() - start:.2f}秒")
    if usage:
        print(f"[Token 用量 - 翻译] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")
    print(f"\n【英文摘要】{result[:120]}...\n")
    TRANSLATION_CACHE[cache_key] = result
    return result


_SYSTEM_BATCH_COT = (
    "你是一位跨学科学术评审专家。"
    "请先进行简短思维链分析，再给出量化分数。"
    "评估维度：研究创新性与逻辑(35%)、期刊质量与分区(40%)、主题匹配度(25%)。"
    "分数范围 0.0-100.0，保留 1 位小数。"
    "必须输出 JSON 数组，不要 markdown，不要解释文字。"
    "每个元素格式："
    '{"index": 1, "thought": "1)创新点... 2)匹配度... 3)综合...", "score": 85.5, "reason": "50字内推荐理由"}'
)


def _build_batch_user_prompt(user_abstract: str, batch: list[dict[str, Any]], start_index: int) -> str:
    lines: list[str] = [
        "请基于用户摘要，对候选论文目标期刊进行评分：",
        f"用户摘要：{user_abstract}",
        "候选论文：",
    ]

    for offset, paper in enumerate(batch):
        idx = start_index + offset + 1
        lines.append(
            (
                f"[{idx}] 标题: {paper.get('title', 'N/A')}\n"
                f"期刊: {paper.get('Journal Name', 'N/A')}\n"
                f"中科院分区: {paper.get('中科院分区', 'N/A')}\n"
                f"JCR分区: {paper.get('JCR分区', 'N/A')}\n"
                f"2023影响因子: {paper.get('2023影响因子', 'N/A')}\n"
                f"被引量: {paper.get('Citations', 0)}\n"
                f"摘要: {str(paper.get('Abstract', ''))[:700]}"
            )
        )

    lines.append("请返回对应 index 的 JSON 数组。")
    return "\n\n".join(lines)


async def _score_batch_cot(user_abstract: str, batch: list[dict[str, Any]], start_index: int) -> list[dict[str, Any]]:
    """一次请求评估一批论文（<=10 篇），返回含 thought 和 score 的结果。"""
    completion = await chat_completion_async(
        messages=[
            {"role": "system", "content": _SYSTEM_BATCH_COT},
            {"role": "user", "content": _build_batch_user_prompt(user_abstract, batch, start_index)},
        ]
    )
    usage = completion.usage
    if usage:
        print(f"[Token 用量 - 批量评分] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")

    raw = completion.choices[0].message.content
    payload = json.loads(_strip_markdown_json_block(raw))
    if not isinstance(payload, list):
        raise ValueError("批量评分返回格式错误：非 JSON 数组")

    normalized: list[dict[str, Any]] = []
    for item in payload:
        idx = int(item.get("index", -1))
        thought = str(item.get("thought", "")).strip()
        reason = str(item.get("reason", "")).strip() or thought[:50]
        score = float(item.get("score", 0.0))
        score = max(0.0, min(100.0, round(score, 1)))
        normalized.append({"index": idx, "thought": thought, "reason": reason, "score": score})
    return normalized


# ── 批量并发评分 + 加权排序 ────────────────────────────────────────────────────

async def batch_score_and_rank(
    papers: list[dict[str, Any]],
    user_abstract: str,
    batch_size: int = 10,
    max_concurrency: int = 3,
    similarity_weight: float = SIMILARITY_WEIGHT,
) -> list[dict[str, Any]]:
    """
    批量评分并排序：
    1. 将 Top-K 候选按 batch_size 切分（默认 10）
    2. 并发请求每个批次，减少总网络请求次数
    3. 按 综合分 + 相似度微调 排序
    """
    if not papers:
        return []

    batches: list[tuple[int, list[dict[str, Any]]]] = []
    for start in range(0, len(papers), batch_size):
        batches.append((start, papers[start : start + batch_size]))

    sem = asyncio.Semaphore(max_concurrency)

    async def _run_one(start_index: int, batch: list[dict[str, Any]]):
        async with sem:
            return await _score_batch_cot(user_abstract, batch, start_index)

    tasks = [_run_one(start_idx, batch) for start_idx, batch in batches]
    raw_results = await asyncio.gather(*tasks, return_exceptions=True)

    by_index: dict[int, dict[str, Any]] = {}
    for result in raw_results:
        if isinstance(result, Exception):
            print(f"批量评分失败：{result}")
            continue
        for item in result:
            idx = int(item["index"])
            by_index[idx] = item

    scored: list[dict[str, Any]] = []
    for idx, paper in enumerate(papers, start=1):
        score_item = by_index.get(idx, {})
        total_score = float(score_item.get("score", 0.0))
        thought = str(score_item.get("thought", "")).strip()
        reason = str(score_item.get("reason", "")).strip() or "模型未返回理由"

        enriched = dict(paper)
        enriched["Total Score"] = round(total_score, 1)
        enriched["Reason"] = reason
        enriched["Thought"] = thought
        scored.append(enriched)

    scored.sort(
        key=lambda x: x.get("Total Score", 0.0) + x.get("similarity", 0.0) * similarity_weight,
        reverse=True,
    )
    return scored
