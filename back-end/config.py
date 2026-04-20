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

def get_ark_api_key() -> str:
    key = os.getenv("ARK_API_KEY", "").strip()
    if not key:
        print("[错误] 未检测到环境变量 ARK_API_KEY。")
        print("请在系统环境变量中配置 ARK_API_KEY，配置方法见：https://www.volcengine.com/docs/82379/1399008")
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
PER_RANGE_COUNT  = 2   # 每个被引区间最多抓取的论文数
TOP_K_PAPERS     = 4   # 相似度筛选后保留的论文数

# ── 排序参数 ────────────────────────────────────────────────────────────────
SIMILARITY_WEIGHT = 5.0  # 加权排序中相似度的权重，可调

# ── 期刊数据库路径 ───────────────────────────────────────────────────────────
import pathlib
BASE_DIR        = pathlib.Path(__file__).parent.parent  # 项目根目录
JOURNAL_CSV     = BASE_DIR / "总分区表.csv"
