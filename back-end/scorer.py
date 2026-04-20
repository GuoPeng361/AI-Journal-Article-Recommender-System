#!/usr/bin/env python
# coding: utf-8
"""
scorer.py - 豆包 AI 评分：翻译、参考评分生成、单篇评分、批量并发评分、加权排序
"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from volcenginesdkarkruntime import Ark

from config import ARK_BASE_URL, ARK_MODEL, SIMILARITY_WEIGHT, get_ark_api_key

# ── 客户端单例 ────────────────────────────────────────────────────────────────
_client: Ark | None = None

def get_client() -> Ark:
    global _client
    if _client is None:
        _client = Ark(base_url=ARK_BASE_URL, api_key=get_ark_api_key())
    return _client


# ── 翻译 ──────────────────────────────────────────────────────────────────────

def translate_to_english(text: str) -> str:
    """若输入包含中文，自动调用豆包翻译为英文学术摘要"""
    if not any('\u4e00' <= c <= '\u9fff' for c in text):
        return text
    print('\n检测到中文输入，翻译中...')
    start = time.time()
    completion = get_client().chat.completions.create(
        model=ARK_MODEL,
        messages=[
            {
                "role": "system",
                "content": "你是一位学术翻译专家。请将用户输入的中文论文摘要翻译为规范的英文学术摘要，保留专业术语，只输出翻译结果，不要任何解释。"
            },
            {"role": "user", "content": text}
        ]
    )
    result = completion.choices[0].message.content.strip()
    usage  = completion.usage
    print(f"翻译完成，耗时: {time.time() - start:.2f}秒")
    print(f"[Token 用量 - 翻译] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")
    print(f"\n【英文摘要】{result[:120]}...\n")
    return result


# ── 参考评分生成（批量 10 篇，带详细分析）────────────────────────────────────

_SYSTEM_FORSHOT = (
    "# 角色设定\n"
    "你是一位学术论文评分专家，负责对多篇跨学科论文进行专业、客观的质量评估。"
    "基于提供的元数据，你需要通过横向对比给出公正的分数，并仅基于摘要内容说明评分依据。\n\n"
    "# 能力要求\n"
    "1. **核心评估维度**：\n"
    "   - 摘要质量（研究价值/创新性/逻辑性，权重25%）\n"
    "   - 期刊等级（影响因子/分区，权重50%）\n"
    "   - 被引量（权重25%，若无数据则重新分配权重）\n\n"
    "2. **评分规则**：\n"
    "   - 百分制一位小数，区间[0.0,100.0]\n"
    "   - 期刊等级：一区基准分90.0±10.0，二区70.0±10.0，三区50.0±10.0，四区30.0±10.0\n"
    "   - 必须确保多篇论文评分具有区分度（相同分区论文分差≥3.0）\n\n"
    "3. **跨学科适配**：避免学科特异性标准，重点关注学术通用指标\n\n"
    "# 输出格式\n"
    "[论文标题]\n[摘要文本]\n评分：XX.X/100.0\n\n（空一行）"
)

def generate_reference_scores(sample_papers_str: str) -> str:
    """对 10 篇样本论文生成带详细分析的参考评分"""
    completion = get_client().chat.completions.create(
        model=ARK_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_FORSHOT},
            {"role": "user",   "content": sample_papers_str}
        ]
    )
    usage = completion.usage
    print(f"[Token 用量 - 生成参考评分] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")
    return completion.choices[0].message.content


# ── 单篇评分 ──────────────────────────────────────────────────────────────────

_SYSTEM_SCORE_TMPL = (
    "# AI学术论文评分助手\n\n"
    "## 定位\n跨学科论文质量评估专家，基于摘要内容进行客观量化评分\n\n"
    "## 输入输出规范\n"
    "- **输入**：论文摘要文本（任意学科）\n"
    "- **输出**：纯数字分数（0.0-100.0，保留一位小数）\n\n"
    "## 评分范例\n{shot}\n\n"
    "## 执行规则\n"
    "1. 严格应用管理员提供的评分标准\n"
    "2. 禁止添加分数以外的任何说明\n"
    "3. 输出格式示例：`87.5`"
)

def score_abstract(abstract: str, reference_shot: str) -> float:
    """对单篇摘要返回 0-100 的数值评分"""
    completion = get_client().chat.completions.create(
        model=ARK_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_SCORE_TMPL.format(shot=reference_shot)},
            {"role": "user",   "content": abstract}
        ]
    )
    usage = completion.usage
    print(f"[Token 用量 - 单篇评分] 输入: {usage.prompt_tokens}  输出: {usage.completion_tokens}  合计: {usage.total_tokens}")
    return float(completion.choices[0].message.content.strip())


# ── 批量并发评分 + 加权排序 ────────────────────────────────────────────────────

def _score_one_paper(paper: dict, reference_shot: str) -> dict:
    score = score_abstract(paper["Abstract"], reference_shot)
    return {
        "title":        paper["title"],
        "score":        score,
        "similarity":   paper["similarity"],
        "Journal Name": paper["Journal Name"],
        "2023影响因子":  paper["2023影响因子"],
        "5年影响因子":   paper["5年影响因子"],
        "JCR分区":      paper["JCR分区"],
        "JCR排名":      paper["JCR排名"],
        "中科院分区":    paper["中科院分区"],
    }


def batch_score_and_rank(
    papers: list,
    user_score: float,
    reference_shot: str,
    max_workers: int = 8,
    similarity_weight: float = SIMILARITY_WEIGHT,
) -> list:
    """
    并发对所有候选论文评分，并按加权公式排序：
      key = |paper_score - user_score| - similarity * weight
    """
    scored = []
    total  = len(papers)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_score_one_paper, p, reference_shot): p for p in papers}
        done = 0
        for future in as_completed(futures):
            try:
                scored.append(future.result())
            except Exception as e:
                print(f"评分出错: {e}")
            done += 1
            print(f"评分进度: {done}/{total}", end="\r")

    print()  # 换行
    scored.sort(key=lambda x: abs(x["score"] - user_score) - (x["similarity"] * similarity_weight))
    return scored
