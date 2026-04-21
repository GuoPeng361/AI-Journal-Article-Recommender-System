#!/usr/bin/env python
# coding: utf-8
"""
config.py - 全局配置：模型名称、API 参数、检索参数等
"""

import os
import sys

# ── HuggingFace 镜像（需在导入 transformers/sentence_transformers 前设置）──
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

# ── Embedding 模型 ──────────────────────────────────────────────────────────
SPECTER_MODEL_NAME = "allenai/specter2_base"

# ── 豆包 Ark API ────────────────────────────────────────────────────────────
ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
ARK_MODEL    = "doubao-seed-1-8-251228"

# 可在此处直接填写 API Key（优先级高于环境变量）；留空则从环境变量 ARK_API_KEY 读取
ARK_API_KEY  = ""

def get_ark_api_key() -> str:
    key = ARK_API_KEY.strip() or os.getenv("ARK_API_KEY", "").strip()
    if not key:
        print("[错误] 未找到 ARK_API_KEY。")
        print("请在 config.py 中设置 ARK_API_KEY，或配置同名环境变量。")
        print("配置方法见：https://www.volcengine.com/docs/82379/1399008")
        sys.exit(1)
    return key

# ── OpenAlex 检索参数 ────────────────────────────────────────────────────────
CITATION_RANGES = [
    (0, 3),
    (3, 10),
    (10, 100),
    (100, 1000),
    (1000, 10000),
    (10000, 100000),
]
PER_RANGE_COUNT  = 30   # 每个被引区间最多抓取的论文数（优化4：扩大召回池，提升Top-K质量）
TOP_K_PAPERS     = 20   # 相似度筛选后保留的论文数

# ── 排序参数 ────────────────────────────────────────────────────────────────
SIMILARITY_WEIGHT = 5.0  # 加权排序中相似度的权重，可调

# ── 期刊数据库路径 ───────────────────────────────────────────────────────────
import pathlib
BASE_DIR        = pathlib.Path(__file__).parent.parent  # 项目根目录
JOURNAL_CSV     = BASE_DIR / "总分区表.csv"
