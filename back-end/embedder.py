#!/usr/bin/env python
# coding: utf-8
"""
embedder.py - 模型加载、关键词提取、文本向量化
"""

import sys
from keybert import KeyBERT
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

from config import SPECTER_MODEL_NAME

# ── 模型初始化（模块级单例，只加载一次）────────────────────────────────────────
try:
    _st_model  = SentenceTransformer(SPECTER_MODEL_NAME)
    kw_model   = KeyBERT(model=_st_model)
    specter_model = _st_model
except Exception as e:
    print(f"[错误] 模型加载失败：{e}")
    print(f"请确认模型 '{SPECTER_MODEL_NAME}' 已下载，或执行：")
    print(f"  python -c \"from sentence_transformers import SentenceTransformer; SentenceTransformer('{SPECTER_MODEL_NAME}')\"")
    sys.exit(1)


def extract_keywords(text: str, top_n: int = 4) -> list[str]:
    """从文本中提取 top_n 个关键词/短语"""
    keywords = kw_model.extract_keywords(
        text, keyphrase_ngram_range=(1, 2), stop_words="english", top_n=top_n
    )
    return [kw for kw, _ in keywords]


def embed_text(text: str):
    """将文本编码为向量"""
    return specter_model.encode(text)


def compute_similarity(vec_a, vec_b) -> float:
    """计算两个向量的余弦相似度"""
    return cosine_similarity(vec_a.reshape(1, -1), vec_b.reshape(1, -1))[0][0]
