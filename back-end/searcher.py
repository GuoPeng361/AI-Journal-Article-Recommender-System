#!/usr/bin/env python
# coding: utf-8
"""
searcher.py - OpenAlex 异步检索、摘要解码、相似度筛选与查询扩展
"""

import asyncio
import csv
import json
from typing import Any
from urllib.parse import quote

import aiohttp
from cachetools import TTLCache
from volcenginesdkarkruntime import Ark

from config import ARK_BASE_URL, ARK_MODEL, CITATION_RANGES, JOURNAL_CSV, PER_RANGE_COUNT, get_ark_api_key
from embedder import extract_keywords, embed_text, compute_similarity


# ── 本地缓存（避免重复外部请求）──────────────────────────────────────────────
OPENALEX_CACHE: TTLCache = TTLCache(maxsize=256, ttl=1800)
QUERY_EXPANSION_CACHE: TTLCache = TTLCache(maxsize=256, ttl=1800)


# ── Ark 客户端（用于 Query 扩展）────────────────────────────────────────────
_sync_ark_client: Ark | None = None

try:
    from volcenginesdkarkruntime import AsyncArk
except ImportError:
    AsyncArk = None

_async_ark_client = None


def _get_sync_ark_client() -> Ark:
    global _sync_ark_client
    if _sync_ark_client is None:
        _sync_ark_client = Ark(base_url=ARK_BASE_URL, api_key=get_ark_api_key())
    return _sync_ark_client


def _get_async_ark_client():
    global _async_ark_client
    if AsyncArk is None:
        return None
    if _async_ark_client is None:
        _async_ark_client = AsyncArk(base_url=ARK_BASE_URL, api_key=get_ark_api_key())
    return _async_ark_client


async def _ark_chat_async(messages: list[dict[str, str]], model: str = ARK_MODEL):
    """优先走异步 SDK；若环境不支持则自动退化为线程池执行同步调用。"""
    async_client = _get_async_ark_client()
    if async_client is not None:
        return await async_client.chat.completions.create(model=model, messages=messages)

    sync_client = _get_sync_ark_client()
    return await asyncio.to_thread(sync_client.chat.completions.create, model=model, messages=messages)


# ── 工具函数 ─────────────────────────────────────────────────────────────────

def reconstruct_abstract(abstract_inverted_index: dict) -> str:
    """将 OpenAlex 倒排索引格式的摘要还原为正文"""
    if not abstract_inverted_index:
        return ""
    positions = {}
    for word, poses in abstract_inverted_index.items():
        for pos in poses:
            positions[pos] = word
    return " ".join(positions[i] for i in sorted(positions))


def _strip_markdown_json_block(raw_text: str) -> str:
    """去除模型输出中可能包裹的 markdown 代码块。"""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return text.strip()


def _build_query_from_keywords(keywords: list[str]) -> str:
    """将关键词列表转换为 OpenAlex 布尔检索表达式。"""
    cleaned = [kw.strip() for kw in keywords if kw and kw.strip()]
    if not cleaned:
        return ""

    quoted = [f'"{kw}"' for kw in cleaned]
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return f"({quoted[0]} AND {quoted[1]})"
    return f"(({quoted[0]} AND {quoted[1]}) OR ({' OR '.join(quoted[2:])}))"


def build_query_from_keywords(keywords: list[str]) -> str:
    """对外暴露：将关键词列表转换为 OpenAlex 布尔检索表达式。"""
    return _build_query_from_keywords(keywords)


async def generate_openalex_query(user_abstract: str) -> tuple[str, list[str]]:
    """
    使用大模型基于用户摘要生成 OpenAlex 布尔检索式。
    返回：(query_expression, keywords_for_ui)
    """
    cache_key = user_abstract.strip()
    if cache_key in QUERY_EXPANSION_CACHE:
        cached_query, cached_keywords = QUERY_EXPANSION_CACHE[cache_key]
        return str(cached_query), list(cached_keywords)

    # 兜底策略同样坚持“高召回 + 最多 1 个 AND”
    fallback_keywords = extract_keywords(user_abstract, top_n=4)
    fallback_concepts = fallback_keywords[:2] if fallback_keywords else []
    fallback_query = _build_query_from_keywords(fallback_concepts)

    messages = [
        {
            "role": "system",
            "content": (
                "你是 OpenAlex 学术检索策略专家。你的最高目标是：初筛高召回（优先找回数百篇候选），而不是高精确。"
                "请严格执行以下硬规则，任何一条都不得违反：\n"
                "1) 只允许保留 1-2 个宏观学术概念；必须忽略细节词（量表名、缩写细枝末节、长方法名、局部变量）。\n"
                "2) 每个概念只做同义扩展，用 OR 连接。\n"
                "3) 全部检索式中 AND 的数量绝对不能超过 1 个。\n"
                "4) 若只有 1 个概念，禁止使用 AND。\n"
                "5) 检索式必须短、泛化、可扩展，禁止三重以上概念串联。\n"
                "6) 若你犹豫，请选择更宽松、更泛化的词，不要选择更具体的词。\n"
                "输出必须是 JSON，且仅输出 JSON，不要 markdown，不要解释。"
            ),
        },
        {
            "role": "user",
            "content": (
                "请基于下面摘要生成高召回 OpenAlex 检索式。"
                "请先内部完成概念抽象，但最终只输出 JSON。\n\n"
                "JSON 格式必须严格为：\n"
                "{\n"
                '  "concepts": ["概念1", "概念2(可选)"],\n'
                '  "keywords": ["同义词1", "同义词2", "同义词3"],\n'
                '  "query": "(\"...\" OR \"...\") AND (\"...\" OR \"...\")"\n'
                "}\n\n"
                "其中 concepts 长度只能是 1 或 2。query 中 AND 只能出现 0 或 1 次。\n\n"
                f"用户摘要：\n{user_abstract}"
            ),
        },
    ]

    try:
        completion = await _ark_chat_async(messages)
        raw = completion.choices[0].message.content
        payload = json.loads(_strip_markdown_json_block(raw))

        query = str(payload.get("query", "")).strip()
        keywords = [str(x).strip() for x in payload.get("keywords", []) if str(x).strip()]
        concepts = [str(x).strip() for x in payload.get("concepts", []) if str(x).strip()]

        # 代码层二次防线：强制裁剪为最多 2 个核心概念，避免模型输出过拟合长尾表达
        concepts = concepts[:2]

        # 若模型返回的 query 不满足规则，优先按 concepts 重建，保证 AND <= 1
        and_count = query.upper().count(" AND ") if query else 0
        if and_count > 1 or not query:
            query = _build_query_from_keywords(concepts)

        # 若仍为空，再用关键词前两个兜底重建
        if not query:
            query = _build_query_from_keywords(keywords[:2])

        # 若关键词缺失，回填为 concepts（用于前端编辑）
        if not keywords:
            keywords = concepts

        # 最终兜底：关键词也限制为前 4 个，防止前端被细粒度词污染
        keywords = keywords[:4]

        if not query:
            query = fallback_query
        if not keywords:
            keywords = fallback_concepts or fallback_keywords
    except Exception as e:
        print(f"[generate_openalex_query] LLM 扩展失败，使用关键词兜底：{e}")
        query = fallback_query
        keywords = fallback_concepts or fallback_keywords

    QUERY_EXPANSION_CACHE[cache_key] = (query, keywords)
    return query, keywords


async def _get_with_retries(session: aiohttp.ClientSession, url: str, retries: int = 3, backoff: float = 1.5):
    """带重试机制的异步 HTTP GET。"""
    for attempt in range(1, retries + 1):
        try:
            async with session.get(url) as response:
                if response.status == 200:
                    return await response.json()
                print(f"请求失败 (状态码 {response.status})，第 {attempt}/{retries} 次重试...")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            print(f"请求异常：{e}，重试中...")
        await asyncio.sleep(backoff * attempt)
    print(f"最终请求失败：{url}")
    return None


# ── OpenAlex 检索 ─────────────────────────────────────────────────────────────

async def _fetch_range_results_async(
    session: aiohttp.ClientSession,
    query_encoded: str,
    min_cite: int,
    max_cite: int,
    per_range_count: int,
    target_journals: list[str] | None = None,
) -> list[dict[str, Any]]:
    """抓取单个被引区间的论文列表。"""
    cite_filter = f"{min_cite}-{max_cite}" if max_cite else f">{min_cite - 1}"
    filters = [
        f"abstract.search:{query_encoded}",
        f"cited_by_count:{cite_filter}",
    ]

    # 若用户指定了目标期刊，则拼接 OpenAlex 期刊名称过滤条件（OR 使用 |）
    cleaned_journals = [j.strip() for j in (target_journals or []) if j and j.strip()]
    if cleaned_journals:
        journal_expr = "|".join(cleaned_journals)
        journal_expr_encoded = quote(journal_expr, safe="|")
        filters.append(f"primary_location.source.display_name.search:{journal_expr_encoded}")

    filter_param = ",".join(filters)
    url = (
        f"https://api.openalex.org/works"
        f"?filter={filter_param}"
        f"&per-page={per_range_count}"
    )
    data = await _get_with_retries(session, url)
    return data.get("results", []) if data else []


async def search_openalex_async(
    query_expression: str,
    per_range_count: int = PER_RANGE_COUNT,
    target_journals: list[str] | None = None,
) -> list[dict[str, Any]]:
    """异步并发抓取各被引区间论文，并对相同检索式做 TTL 缓存。"""
    query = query_expression.strip()
    if not query:
        return []

    cleaned_journals = [j.strip() for j in (target_journals or []) if j and j.strip()]
    journal_key = "|".join(sorted(set(cleaned_journals), key=str.lower))
    cache_key = f"{query}|{per_range_count}|{journal_key}"
    if cache_key in OPENALEX_CACHE:
        # 返回副本，避免调用方误改缓存内容
        return [dict(p) for p in OPENALEX_CACHE[cache_key]]

    query_encoded = quote(query)
    timeout = aiohttp.ClientTimeout(total=20)
    connector = aiohttp.TCPConnector(limit=32)

    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        tasks = [
            _fetch_range_results_async(session, query_encoded, mn, mx, per_range_count, cleaned_journals)
            for mn, mx in CITATION_RANGES
        ]
        responses = await asyncio.gather(*tasks, return_exceptions=True)

    all_results: list[dict[str, Any]] = []
    for item in responses:
        if isinstance(item, Exception):
            print(f"某个区间下载出错: {item}")
            continue
        all_results.extend(item)

    # 不同被引区间可能返回重复论文（同一 OpenAlex id），此处按 id 去重
    deduped_results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for paper in all_results:
        paper_id = str(paper.get("id") or "").strip()
        if paper_id:
            if paper_id in seen_ids:
                continue
            seen_ids.add(paper_id)
            deduped_results.append(paper)
        else:
            # 极少数无 id 数据保留，避免误删有效记录
            deduped_results.append(paper)

    OPENALEX_CACHE[cache_key] = list(deduped_results)
    return deduped_results


# ── 单篇论文处理 ──────────────────────────────────────────────────────────────

def _process_paper(paper: dict, user_vec) -> dict | None:
    """向量化单篇论文并计算与用户摘要的相似度"""
    abstract_text = reconstruct_abstract(paper.get("abstract_inverted_index"))
    if not abstract_text:
        return None

    # ── 优化2：拼接标题+摘要，符合 SPECTER 模型官方推荐输入格式 ──────────────
    title_text = paper.get("title") or ""
    combined_text = f"{title_text} [SEP] {abstract_text}" if title_text else abstract_text
    # ────────────────────────────────────────────────────────────────────────

    try:
        # 使用拼接后的文本计算向量，语义特征更丰富
        paper_vec = embed_text(combined_text)
        sim = float(compute_similarity(user_vec, paper_vec))
    except Exception as e:
        print(f"处理出错: {e}")
        return None

    oa_info    = paper.get("open_access") or {}
    source_info = ((paper.get("primary_location") or {}).get("source") or {})
    apc_list   = source_info.get("apc_prices") or []
    apc_str    = (
        ", ".join(f"{a['price']} {a['currency']}" for a in apc_list if a.get("price"))
        if apc_list else "N/A"
    )

    return {
        "title":            paper.get("title"),
        "id":               paper.get("id"),
        "year":             paper.get("publication_year"),
        "Abstract":         abstract_text,
        "Publication Date": paper.get("publication_date", "N/A"),
        "Journal Name":     source_info.get("display_name", "N/A"),
        "Journal Type":     paper.get("type") or paper.get("type_crossref") or "N/A",
        "Citations":        paper.get("cited_by_count", 0),
        "similarity":       sim,
        "is_oa":            oa_info.get("is_oa", False),
        "oa_status":        oa_info.get("oa_status", "unknown"),
        "apc":              apc_str,
        # ── 优化3A：存入 ISSN-L，供后续精准匹配期刊 ──────────────────────────
        "issn_l":           source_info.get("issn_l") or "",
        # ────────────────────────────────────────────────────────────────────
    }


# ── 期刊信息补充 ──────────────────────────────────────────────────────────────

def enrich_with_journal_info(papers: list) -> list:
    """从本地 CSV 补充期刊分区、影响因子等信息"""
    for paper in papers:
        paper.setdefault("2023影响因子", "N/A")
        paper.setdefault("5年影响因子", "N/A")
        paper.setdefault("JCR分区",    "N/A")
        paper.setdefault("JCR排名",    "N/A")
        paper.setdefault("中科院分区",  "N/A")

    # ── 优化3B：同时建立 ISSN 索引和名称索引 ────────────────────────────────
    journal_name_map = {}  # 键: 期刊名小写无空格
    journal_issn_map = {}  # 键: ISSN（如 CSV 含 issn 列则使用）
    try:
        with open(JOURNAL_CSV, mode="r", encoding="utf-8-sig") as f:
            for line in csv.DictReader(f):
                # 名称索引（降级匹配）
                name_key = line["journal_name"].lower().replace(" ", "")
                journal_name_map[name_key] = line
                # ISSN 索引（精准匹配，优先）
                issn_val = line.get("issn", "").strip()
                if issn_val:
                    journal_issn_map[issn_val.lower()] = line
    except FileNotFoundError:
        print(f"[警告] 期刊数据库文件未找到：{JOURNAL_CSV}，将跳过期刊信息补充。")
        return papers
    # ────────────────────────────────────────────────────────────────────────

    for paper in papers:
        # ── 优化3C：优先 ISSN 精准匹配，失败后降级名称模糊匹配 ───────────────
        row = None
        issn_l = paper.get("issn_l", "").strip().lower()
        if issn_l and issn_l in journal_issn_map:
            row = journal_issn_map[issn_l]  # ISSN 命中
        else:
            name_key = paper["Journal Name"].lower().replace(" ", "")
            if name_key in journal_name_map:
                row = journal_name_map[name_key]  # 名称命中
        # ────────────────────────────────────────────────────────────────────

        if row:
            paper["2023影响因子"] = row["if2023"]
            paper["5年影响因子"]  = row["if5year"]
            paper["JCR分区"]     = row["jcr"]
            paper["JCR排名"]     = row["rank"]
            paper["中科院分区"]   = row["cas"]

    return papers


