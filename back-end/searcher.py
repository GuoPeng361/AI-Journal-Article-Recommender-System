#!/usr/bin/env python
# coding: utf-8
"""
searcher.py - OpenAlex 检索、摘要解码、相似度筛选
"""

import time
import csv
import requests
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor, as_completed

from config import CITATION_RANGES, PER_RANGE_COUNT, TOP_K_PAPERS, JOURNAL_CSV
from embedder import extract_keywords, embed_text, compute_similarity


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


def get_with_retries(url: str, retries: int = 3, backoff: int = 2):
    """带重试机制的 HTTP GET"""
    for attempt in range(retries):
        try:
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                return response
            print(f"请求失败 (状态码 {response.status_code})，重试中...")
        except requests.exceptions.RequestException as e:
            print(f"请求异常：{e}，重试中...")
        time.sleep(backoff * (attempt + 1))
    print(f"最终请求失败：{url}")
    return None


# ── OpenAlex 检索 ─────────────────────────────────────────────────────────────

def _fetch_range_results(query_encoded: str, min_cite: int, max_cite: int, per_range_count: int) -> list:
    """抓取单个被引区间的论文列表"""
    cite_filter = f"{min_cite}-{max_cite}" if max_cite else f">{min_cite - 1}"
    url = (
        f"https://api.openalex.org/works"
        f"?filter=abstract.search:{query_encoded},"
        f"cited_by_count:{cite_filter}"
        f"&per-page={per_range_count}"
    )
    response = get_with_retries(url)
    return response.json().get("results", []) if response else []


def search_openalex(keywords: list[str], per_range_count: int = PER_RANGE_COUNT) -> list:
    """
    并发抓取各被引区间论文。
    前2个关键词用 AND 精准匹配，其余用 OR 扩展召回。
    """
    if len(keywords) >= 2:
        core = " AND ".join(keywords[:2])
        rest = keywords[2:]
        query = f"({core}) OR ({' OR '.join(rest)})" if rest else core
    else:
        query = " AND ".join(keywords)

    query_encoded = quote(query)
    all_results = []

    with ThreadPoolExecutor(max_workers=len(CITATION_RANGES)) as executor:
        futures = [
            executor.submit(_fetch_range_results, query_encoded, mn, mx, per_range_count)
            for mn, mx in CITATION_RANGES
        ]
        for future in as_completed(futures):
            try:
                results = future.result()
                if results:
                    all_results.extend(results)
            except Exception as e:
                print(f"某个区间下载出错: {e}")

    return all_results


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


# ── 主检索流程 ────────────────────────────────────────────────────────────────

def online_similar_search(user_abstract: str, top_k: int = TOP_K_PAPERS, max_workers: int = 8) -> list:
    """
    完整检索流程：关键词提取 → OpenAlex 抓取 → 相似度计算 → Top-K 筛选
    """
    keywords = extract_keywords(user_abstract, top_n=4)
    print(f"\n【提取关键词】: {keywords}")

    papers = search_openalex(keywords)
    if not papers:
        print("未从 OpenAlex 获取到相关论文。")
        return []

    user_vec = embed_text(user_abstract)
    results = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_process_paper, p, user_vec) for p in papers]
        for future in as_completed(futures):
            result = future.result()
            if result:
                results.append(result)

    results.sort(key=lambda x: x["similarity"], reverse=True)
    return results[:top_k]
