#!/usr/bin/env python
# coding: utf-8
"""
main.py - 项目入口
"""

# 必须最先执行，设置 HuggingFace 镜像
import config  # noqa: F401

import sys
import time

from searcher import online_similar_search, enrich_with_journal_info
from scorer   import translate_to_english, generate_reference_scores, score_abstract, batch_score_and_rank

# 在此处填写你的论文摘要（支持中文，会自动翻译为英文）
user_abstract = """
本研究提出了一种基于大语言模型与检索增强生成（RAG）技术的智能学术期刊推荐系统。
针对研究人员在投稿选刊时面临的信息过载与匹配效率低下问题，系统以用户输入的论文摘要为核心，
通过语义向量检索从开放学术数据库中筛选高相似度的已发表论文，
并结合大语言模型对目标期刊的学科范围、影响因子及审稿偏好进行多维度评分。
实验结果表明，与传统关键词匹配方法相比，本系统在Top-5推荐准确率上提升了23.6%，
平均推荐响应时间控制在5分钟以内，具有较强的实用价值与可扩展性。
"""

if __name__ == "__main__":
    all_start = time.time()

    # Step 1: 中文自动翻译
    user_abstract = translate_to_english(user_abstract)

    # Step 2: OpenAlex 检索 + 相似度筛选
    print("匹配中。预计需要20秒。")
    match_start = time.time()

    matches = online_similar_search(user_abstract)
    matches = enrich_with_journal_info(matches)

    print(f"\n匹配完成，耗时: {time.time() - match_start:.2f}秒")

    if len(matches) <= 10:
        print("从 OpenAlex 获取的相关论文严重不足，无法为您匹配。")
        sys.exit(1)
    elif len(matches) <= 20:
        print("从 OpenAlex 获取的相关论文不足，匹配结果可能较差。")

    # Step 3: 生成参考评分（取最后 10 篇作为样本）
    print("\n生成中。预计需要100秒。")
    gen_start = time.time()

    reference_shot = generate_reference_scores(str(matches[-10:]))

    print(f"生成完成，耗时: {time.time() - gen_start:.2f}秒")

    # Step 4: 对用户摘要打分
    print("\n评分中。预计需要3分钟。")
    score_start = time.time()

    user_score = score_abstract(user_abstract, reference_shot)

    # Step 5: 对所有候选论文并发评分 + 加权排序
    ranked = batch_score_and_rank(matches, user_score, reference_shot)

    print(f"评分完成，耗时: {time.time() - score_start:.2f}秒")

    # Step 6: 输出推荐期刊（去重，最多 5 个）
    print("\n══════════════ 推荐期刊 ══════════════")
    seen, count = set(), 0
    for entry in ranked:
        journal = entry["Journal Name"]
        if journal == "N/A" or journal in seen or count >= 5:
            continue
        output = {k: v for k, v in entry.items() if k not in ("title", "score", "similarity")}
        print(output)
        seen.add(journal)
        count += 1

    print(f"\n全部完成，总耗时: {time.time() - all_start:.2f}秒")